import {
  area, bounds, decodePolyline, formatArea, formatDuration, formatLength, formatPeople, length, parseCoordinates, polygonParameter, toFeatures
} from './geometry.mjs'
import { startAddress } from './address-panel.mjs'
import { addImagery, startImagery } from './imagery-panel.mjs'
import { startVn2000, vn2000Text } from './vn2000-panel.mjs'

const services = window.SERVICES
const running = {}
const $ = id => document.getElementById(id)
const COVERAGE = [[100, 4], [118.8, 24.5]]
const empty = () => ({ type: 'FeatureCollection', features: [] })

let map
let mode = 'info'
let clicks = [] // points clicked so far in the current mode
let drawings = []
let popup
let places = null // offline search that comes with the map, used when the search add-on is off
let measureCover // shares of the land cover in an area, when the imagery add-on is on
let request = 0 // number of the latest request: a slow answer must not replace a newer one

const say = text => { $('status').textContent = text }

// Error codes of Valhalla that visitors meet.
const routingErrors = { 154: 'quá xa', 170: 'không có đường nối tới đó', 171: 'gần điểm đã bấm không có đường', 442: 'không có đường nối tới đó' }

async function getJson (url) {
  const response = await fetch(url).catch(() => { throw new Error('dịch vụ không trả lời') })
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) throw new Error(routingErrors[body?.error_code] ?? body?.error?.message ?? body?.error ?? `dịch vụ báo lỗi HTTP ${response.status}`)
  return body
}

// ---------- Start ----------

/** The map server brings MapLibre with it, so this page needs nothing from the Internet. */
async function loadMapLibre () {
  const css = Object.assign(document.createElement('link'), { rel: 'stylesheet', href: `${services.map}/maplibre-gl.css` })
  const script = Object.assign(document.createElement('script'), { src: `${services.map}/maplibre-gl.js` })
  document.head.append(css, script)
  await new Promise((resolve, reject) => { script.onload = resolve; script.onerror = reject })
}

/** Shows the tools of the add-ons that answer. The gateway leaves those out of config.js that visitors may not use. */
async function detectServices () {
  const probes = {
    search: '/status?format=json',
    routing: '/status',
    features: '/collections.json',
    tiles: '/provinces',
    terrain: '/elevation',
    address: '/health',
    imagery: '/landcover'
  }
  await Promise.all(Object.entries(probes).map(async ([name, path]) => {
    if (!services[name]) return
    try {
      running[name] = (await fetch(services[name] + path, { signal: AbortSignal.timeout(5000) })).ok
    } catch {
      running[name] = false
    }
  }))
  // The population is loaded into the gis add-on on its own.
  running.population = running.features && await fetch(`${services.features}/functions/population.json`, { signal: AbortSignal.timeout(5000) }).then(r => r.ok, () => false)
  for (const element of document.querySelectorAll('[data-needs]')) element.hidden = !running[element.dataset.needs]
  $('layers').hidden = !running.tiles && !running.terrain && !running.imagery
  if (!running.search) {
    // Maps released before this search was added do not have the file.
    places = await import(`${services.map}/files/vn-places.js`).then(m => new m.VnPlaces(`${services.map}/files/`), () => null)
  }
  if (running.search || places) $('query').placeholder = 'Địa danh hoặc toạ độ'
}

/** Own layers go below the labels, so that Hoang Sa, Truong Sa and place names always stay visible. */
function addLayer (layer) {
  map.addLayer(layer, map.getStyle().layers.find(l => l.type === 'symbol')?.id)
}

function addOwnLayers () {
  for (const id of ['reach', 'route', 'drawings', 'sketch']) map.addSource(id, { type: 'geojson', data: empty() })
  addLayer({ id: 'reach', type: 'fill', source: 'reach', paint: { 'fill-color': '#17607a', 'fill-opacity': 0.25 } })
  addLayer({ id: 'route-case', type: 'line', source: 'route', layout: { 'line-join': 'round', 'line-cap': 'round' }, paint: { 'line-color': '#fff', 'line-width': 8 } })
  addLayer({ id: 'route', type: 'line', source: 'route', layout: { 'line-join': 'round', 'line-cap': 'round' }, paint: { 'line-color': '#1f6fd1', 'line-width': 5 } })
  for (const source of ['drawings', 'sketch']) {
    const color = source === 'sketch' ? '#d1571f' : '#8a2f6b'
    const only = type => ['==', ['geometry-type'], type]
    addLayer({ id: `${source}-fill`, type: 'fill', source, filter: only('Polygon'), paint: { 'fill-color': color, 'fill-opacity': 0.15 } })
    addLayer({ id: `${source}-line`, type: 'line', source, filter: ['!', only('Point')], paint: { 'line-color': color, 'line-width': 2.5 } })
    addLayer({ id: `${source}-point`, type: 'circle', source, filter: only('Point'), paint: { 'circle-color': color, 'circle-radius': 5, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 } })
  }
}

// ---------- Search and position ----------

function showPopup (at, text) {
  popup?.remove()
  popup = new window.maplibregl.Popup({ maxWidth: '280px' }).setLngLat(at).setText(text).addTo(map)
  return popup
}

/** Moves to [[west, south], [east, north]], in the part of the map that the panel does not cover. */
function fit (box, maxZoom = 16) {
  const { right, bottom } = $('panel').getBoundingClientRect()
  const phone = window.matchMedia('(max-width: 600px)').matches
  map.fitBounds(box, { maxZoom, padding: { top: phone ? bottom + 60 : 60, left: phone ? 60 : right + 60, right: 60, bottom: 60 } })
}

const coordinateText = ([lon, lat]) => `${lat.toFixed(6)}, ${lon.toFixed(6)}`

async function addressOf ([lon, lat]) {
  if (running.search) {
    const zoom = Math.min(18, Math.max(5, Math.round(map.getZoom()) + 2))
    const found = await getJson(`${services.search}/reverse?format=jsonv2&accept-language=vi&lat=${lat}&lon=${lon}&zoom=${zoom}`)
    if (found.display_name) return found.display_name
  }
  if (running.features) {
    const p = (await getJson(`${services.features}/functions/locate/items.json?lon=${lon}&lat=${lat}`)).features?.[0]?.properties
    if (p) return [p.commune, p.province, p.country].filter(Boolean).join(', ')
  }
  const p = await places?.locate(lon, lat)
  return p ? `${p.commune}, ${p.province}, Việt Nam` : ''
}

async function showPosition (at) {
  const shown = showPopup(at, coordinateText(at) + vn2000Text(at, ''))
  const address = await addressOf(at).catch(() => '')
  if (address && popup === shown && shown.isOpen()) showPopup(at, `${address}\n${coordinateText(at)}${vn2000Text(at, address)}`)
}

/** [{ text, lon, lat, box }], box being [[west, south], [east, north]] */
async function findPlaces (query) {
  if (!running.search) {
    return (await places.search(query)).map(({ name, commune, province, lon, lat }) => ({
      text: [...new Set([name, commune, province, 'Việt Nam'])].filter(Boolean).join(', '), lon, lat, box: [[lon, lat], [lon, lat]]
    }))
  }
  const found = await getJson(`${services.search}/search?format=jsonv2&accept-language=vi&limit=8&q=${encodeURIComponent(query)}`)
  return found.map(place => {
    const [south, north, west, east] = place.boundingbox.map(Number)
    return { text: place.display_name, lon: Number(place.lon), lat: Number(place.lat), box: [[west, south], [east, north]] }
  })
}

/** Before looking for a position that takes time: the answer is a function, false once something newer is shown or asked. */
function newest () {
  popup?.remove()
  popup = null
  const id = request
  return () => id === request && !popup
}

async function search (event) {
  event.preventDefault()
  const query = $('query').value.trim()
  const results = $('results')
  results.replaceChildren()
  results.hidden = true
  const id = ++request
  say('')
  if (!query) return
  const at = parseCoordinates(query)
  if (at) {
    fit([at, at], Math.max(map.getZoom(), 9))
    return showPosition(at)
  }
  if (!running.search && !places) return say('Tìm theo tên cần bật tiện ích search.')
  say('Đang tìm...')
  try {
    const found = await findPlaces(query)
    if (id !== request) return
    say(found.length ? '' : 'Không tìm thấy. Thử tên ngắn hơn.')
    for (const place of found) {
      const button = Object.assign(document.createElement('button'), { type: 'button', textContent: place.text })
      button.onclick = () => {
        fit(place.box)
        showPopup([place.lon, place.lat], place.text)
      }
      const item = document.createElement('li')
      item.append(button)
      results.append(item)
    }
    results.hidden = !found.length
  } catch (error) {
    if (id === request) say(`Không tìm được: ${error.message}`)
  }
}

// ---------- Directions ----------

const toLocation = ([lon, lat]) => ({ lon, lat })
const askRouting = (action, body) => getJson(`${services.routing}/${action}?json=${encodeURIComponent(JSON.stringify(body))}`)

async function showRoute () {
  const id = ++request
  say('Đang tìm đường...')
  try {
    const { trip } = await askRouting('route', {
      locations: clicks.map(toLocation), costing: $('costing').value, language: 'vi-VN', units: 'kilometers'
    })
    if (id !== request) return
    const features = toFeatures({ type: 'MultiLineString', coordinates: trip.legs.map(leg => decodePolyline(leg.shape)) })
    map.getSource('route').setData({ type: 'FeatureCollection', features })
    say(`${formatLength(trip.summary.length * 1000)}, ${formatDuration(trip.summary.time)}`)
    $('steps').replaceChildren(...trip.legs.flatMap(leg => leg.maneuvers).map(step =>
      Object.assign(document.createElement('li'), { textContent: step.instruction })))
    $('steps').hidden = false
    fit(bounds(features))
  } catch (error) {
    if (id === request) say(`Không tìm được đường: ${error.message}`)
  }
}

async function showReach () {
  const id = ++request
  say('Đang tính...')
  try {
    const found = await askRouting('isochrone', {
      locations: [toLocation(clicks[0])], costing: $('costing').value, polygons: true, contours: [{ time: Number($('minutes').value) }]
    })
    if (id !== request) return
    map.getSource('reach').setData(found)
    fit(bounds(found.features))
    const text = `Vùng đi tới được trong ${$('minutes').value} phút`
    say(text)
    if (!running.population) return
    const people = await getJson(`${services.features}/functions/population/items.json?area=${polygonParameter(found.features[0].geometry)}`)
      .then(answer => formatPeople(answer.features[0].properties), () => 'Không tính được số người sinh sống')
    if (id === request) say(`${text}. ${people}`)
  } catch (error) {
    if (id === request) say(`Không tính được: ${error.message}`)
  }
}

// ---------- Drawing and measuring ----------

const drawingModes = { Point: 1, LineString: 2, Polygon: 3 } // points needed

function sizeOf ({ type, coordinates }) {
  const sum = (parts, size) => parts.reduce((total, part) => total + size(part), 0)
  const withoutHoles = ([outer, ...holes]) => area(outer) - sum(holes, area)
  switch (type) {
    case 'Point': return coordinateText(coordinates)
    case 'LineString': return formatLength(length(coordinates))
    case 'MultiLineString': return formatLength(sum(coordinates, length))
    case 'Polygon': return formatArea(withoutHoles(coordinates))
    case 'MultiPolygon': return formatArea(sum(coordinates, withoutHoles))
    case 'MultiPoint': return `${coordinates.length} điểm`
    default: return 'Nhiều hình'
  }
}

function sketchGeometry () {
  if (clicks.length === 1) return { type: 'Point', coordinates: clicks[0] }
  if (mode === 'Polygon' && clicks.length > 2) return { type: 'Polygon', coordinates: [[...clicks, clicks[0]]] }
  return { type: 'LineString', coordinates: clicks }
}

function showSketch () {
  const points = clicks.map(coordinates => ({ type: 'Point', coordinates }))
  const geometries = clicks.length && mode in drawingModes ? [sketchGeometry(), ...points] : points
  map.getSource('sketch').setData({ type: 'FeatureCollection', features: geometries.flatMap(toFeatures) })
  $('finish').hidden = !(mode in drawingModes) || clicks.length < drawingModes[mode]
  if (mode in drawingModes && clicks.length > 1) say(sizeOf(sketchGeometry()))
}

function showDrawings () {
  map.getSource('drawings').setData({ type: 'FeatureCollection', features: drawings })
  $('export').disabled = $('clear').disabled = !drawings.length
  $('drawings').replaceChildren(...drawings.slice(0, 50).map(feature => {
    const item = document.createElement('li')
    const text = document.createElement('span')
    text.textContent = [feature.properties.name, sizeOf(feature.geometry)].filter(Boolean).join(': ')
    const remove = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Xoá' })
    remove.onclick = () => { drawings = drawings.filter(f => f !== feature); showDrawings() }
    item.append(text, remove)
    return item
  }))
  const more = drawings.length - 50
  if (more > 0) $('drawings').append(Object.assign(document.createElement('li'), { textContent: `và ${more.toLocaleString('vi-VN')} hình nữa` }))
}

function finishDrawing () {
  if (!(mode in drawingModes) || clicks.length < drawingModes[mode]) return
  drawings.push({ type: 'Feature', properties: {}, geometry: sketchGeometry() })
  if (mode === 'Polygon') measureCover?.(sketchGeometry())
  clicks = []
  showSketch()
  showDrawings()
  say('Đã lưu hình. Bấm tiếp để vẽ hình mới.')
}

async function importFile () {
  const [file] = $('file').files
  $('file').value = ''
  if (!file) return
  try {
    const features = toFeatures(JSON.parse(await file.text()))
    const box = bounds(features)
    if (!box) throw new Error('empty')
    drawings = drawings.concat(features)
    showDrawings()
    fit(box)
    say(`Đã nhập ${features.length} hình từ ${file.name}`)
  } catch {
    say(`${file.name} không phải GeoJSON hợp lệ (kinh vĩ độ WGS 84), hoặc không có hình nào.`)
  }
}

function exportFile () {
  const blob = new Blob([JSON.stringify({ type: 'FeatureCollection', features: drawings })], { type: 'application/geo+json' })
  const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: 'vn-basemap.geojson' })
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

// ---------- Modes and layers ----------

const hints = {
  info: '',
  route: 'Bấm điểm đi, rồi điểm đến.',
  reach: 'Bấm điểm xuất phát.',
  Point: 'Bấm để đặt điểm.',
  LineString: 'Bấm từng điểm, rồi bấm Xong hoặc phím Enter.',
  Polygon: 'Bấm từng góc, rồi bấm Xong hoặc phím Enter.'
}

function setMode (value) {
  mode = value
  clicks = []
  request++
  popup?.remove()
  for (const id of ['route', 'reach']) map.getSource(id).setData(empty())
  $('steps').hidden = true
  $('travel').hidden = !['route', 'reach'].includes(mode)
  $('minutes-label').hidden = mode !== 'reach'
  map.doubleClickZoom[mode === 'info' ? 'enable' : 'disable']()
  map.getCanvas().style.cursor = mode === 'info' ? '' : 'crosshair'
  showSketch()
  say(hints[mode])
}

function onClick (event) {
  const at = event.lngLat.toArray()
  if (mode === 'info') return showPosition(at)
  if (mode === 'route' && clicks.length === 2) setMode(mode) // another route
  if (mode === 'reach') clicks = []
  clicks.push(at)
  if (mode === 'Point') return finishDrawing()
  showSketch()
  if (mode === 'reach') showReach()
  if (mode === 'route' && clicks.length === 2) showRoute()
}

/** Sources and layers of the add-ons are only requested once switched on. */
const optionalLayers = {
  boundaries () {
    map.addSource('provinces', { type: 'vector', url: `${services.tiles}/provinces` })
    map.addSource('communes', { type: 'vector', url: `${services.tiles}/communes` })
    addLayer({ id: 'boundaries-communes', type: 'line', source: 'communes', 'source-layer': 'communes', minzoom: 9, paint: { 'line-color': '#8a2f6b', 'line-width': 0.8, 'line-opacity': 0.7 } })
    addLayer({ id: 'boundaries-provinces', type: 'line', source: 'provinces', 'source-layer': 'provinces', paint: { 'line-color': '#8a2f6b', 'line-width': 2 } })
  },
  satellite: () => addImagery(map, services.imagery, 'satellite'),
  landcover: () => addImagery(map, services.imagery, 'landcover'),
  hillshade () {
    addElevation('elevation-shade')
    addLayer({ id: 'hillshade', type: 'hillshade', source: 'elevation-shade', paint: { 'hillshade-exaggeration': 0.4 } })
  },
  contours () {
    map.addSource('contours', { type: 'vector', url: `${services.terrain}/contours` })
    addLayer({ id: 'contours', type: 'line', source: 'contours', 'source-layer': 'contour', minzoom: 8, paint: { 'line-color': '#9a6b3c', 'line-opacity': 0.6, 'line-width': ['case', ['get', 'major'], 1.4, 0.6] } })
  }
}
const layerIds = { satellite: ['satellite'], landcover: ['landcover'], boundaries: ['boundaries-communes', 'boundaries-provinces'], hillshade: ['hillshade'], contours: ['contours'] }

function addElevation (id) {
  if (!map.getSource(id)) map.addSource(id, { type: 'raster-dem', url: `${services.terrain}/elevation`, encoding: 'terrarium', tileSize: 256 })
}

function toggleLayer (name, on) {
  if (name === 'relief') {
    // MapLibre recommends a source of its own for terrain, apart from the hillshade.
    addElevation('elevation-relief')
    map.setTerrain(on ? { source: 'elevation-relief', exaggeration: 1.3 } : null)
    return map.easeTo({ pitch: on ? 60 : 0 })
  }
  if (!map.getLayer(layerIds[name][0])) optionalLayers[name]()
  for (const id of layerIds[name]) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none')
}

async function start () {
  try {
    await loadMapLibre()
  } catch {
    return say(`Không mở được bản đồ ở ${services.map}. Chạy "docker compose up -d" trước.`)
  }
  map = new window.maplibregl.Map({
    container: 'map',
    style: `${services.map}/styles/vn/style.json`,
    center: [108, 16],
    zoom: 5,
    minZoom: 4,
    maxBounds: COVERAGE,
    hash: true,
    attributionControl: { compact: true }
  })
  map.addControl(new window.maplibregl.NavigationControl({ visualizePitch: true }), 'top-right')
  map.addControl(new window.maplibregl.ScaleControl(), 'bottom-right')
  await Promise.all([map.once('load'), detectServices()])
  // Same rule as the map's own page: the credits stay open for five seconds or until the map moves.
  const foldCredits = () => document.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
  const timer = setTimeout(foldCredits, 5000)
  map.once('movestart', () => { clearTimeout(timer); foldCredits() })
  addOwnLayers()

  map.on('click', onClick)
  $('search').onsubmit = search
  startVn2000(at => {
    map.flyTo({ center: at, zoom: Math.max(map.getZoom(), 14) })
    showPosition(at)
  }, () => { if (popup?.isOpen()) showPosition(popup.getLngLat().toArray()) })
  if (running.address) {
    startAddress({
      url: services.address,
      getJson,
      findPlaces: running.search || places ? findPlaces : null,
      newest,
      show (place, text, zoom) {
        fit(place.box, zoom)
        showPopup([place.lon, place.lat], text)
      }
    })
  }
  if (running.imagery) measureCover = startImagery({ map, url: services.imagery, getJson })
  $('modes').onchange = event => setMode(event.target.value)
  $('layers').onchange = event => toggleLayer(event.target.dataset.layer, event.target.checked)
  $('travel').onchange = () => {
    if (mode === 'route' && clicks.length === 2) showRoute()
    if (mode === 'reach' && clicks.length) showReach()
  }
  $('finish').onclick = finishDrawing
  $('import').onclick = () => $('file').click()
  $('file').onchange = importFile
  $('export').onclick = exportFile
  $('clear').onclick = () => { drawings = []; showDrawings() }
  document.addEventListener('keydown', event => {
    if (event.target.matches?.('input[type=search], select, button')) return
    if (event.key === 'Enter') finishDrawing()
    if (event.key === 'Escape') setMode(mode)
  })
  window.map = map // for the console and the tests
  document.body.dataset.ready = 'true'
}

start()
