/* global maplibregl */
import { describe } from './poi-types.js'
import { parseCoordinates, VnPlaces } from './vn-places.js'

const ISSUES = 'https://github.com/DoTuanAnh2k1/vn-basemap/issues/new'

const places = new VnPlaces(new URL('.', import.meta.url))
const root = document.documentElement
const styleUrl = () => root.dataset.theme === 'dark' ? 'styles/vn-dark/style.json' : 'styles/vn/style.json'

let saved = null
try { saved = localStorage.getItem('theme') } catch {}
root.dataset.theme = saved || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

const map = new maplibregl.Map({
  container: 'map',
  style: styleUrl(),
  center: [108, 16],
  zoom: 5,
  minZoom: 4,
  maxBounds: [[100, 4], [118.8, 24.5]],
  hash: true,
  attributionControl: { compact: true }
})
window.map = map
map.addControl(new maplibregl.NavigationControl())
// Browsers give the position to https and localhost only.
if (window.isSecureContext) {
  map.addControl(new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: true }))
}

// The credits fold into the "i" button after five seconds or when the map moves, not before:
// https://osmfoundation.org/wiki/Licence/Attribution_Guidelines
const foldCredits = () => document.querySelector('.maplibregl-ctrl-attrib').classList.remove('maplibregl-compact-show')
map.once('load', () => {
  const timer = setTimeout(foldCredits, 5000)
  map.once('movestart', () => { clearTimeout(timer); foldCredits() })
})

function addButton (className, title, icon, onClick) {
  const button = document.createElement('button')
  button.type = 'button'
  button.className = className
  button.title = title
  button.setAttribute('aria-label', title)
  button.innerHTML = `<svg width="18" height="18" viewBox="0 0 18 18">${icon}</svg>`
  button.onclick = onClick
  const box = document.createElement('div')
  box.className = 'maplibregl-ctrl maplibregl-ctrl-group'
  box.append(button)
  map.addControl({ onAdd: () => box, onRemove: () => box.remove() })
  return button
}

addButton('theme-button', 'Đổi nền sáng, tối', '<path d="M9 1a8 8 0 1 0 0 16A8 8 0 0 0 9 1zm0 14.4V2.6a6.4 6.4 0 0 1 0 12.8z"/>', () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark'
  try { localStorage.setItem('theme', root.dataset.theme) } catch {}
  map.setStyle(styleUrl())
})

// What the page draws on the map. A style change drops it all, so it is added again.
const feature = (geometry, properties = {}) => ({ type: 'Feature', properties, geometry })
const drawn = { outline: [], nearby: [], measure: [] }
const LAYERS = [
  { id: 'outline', type: 'line', source: 'outline', paint: { 'line-color': '#d9480f', 'line-width': 2 } },
  { id: 'measure-line', type: 'line', source: 'measure', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#1c6dd0', 'line-width': 3 } },
  { id: 'measure-point', type: 'circle', source: 'measure', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 4, 'circle-color': '#fff', 'circle-stroke-color': '#1c6dd0', 'circle-stroke-width': 2 } },
  { id: 'nearby', type: 'circle', source: 'nearby', paint: { 'circle-radius': 7, 'circle-color': '#d9480f', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } }
]
function draw (id, features) {
  drawn[id] = features
  map.getSource(id)?.setData({ type: 'FeatureCollection', features })
}
map.on('style.load', () => {
  for (const [id, features] of Object.entries(drawn)) map.addSource(id, { type: 'geojson', data: { type: 'FeatureCollection', features } })
  LAYERS.forEach(layer => map.addLayer(layer))
})
const drawOutline = geometry => draw('outline', geometry ? [feature(geometry)] : [])

const coordinates = ({ lng, lat }) => `${lat.toFixed(5)}, ${lng.toFixed(5)}`

async function copy (text) {
  // Not there on a page opened over plain http from another device.
  if (navigator.clipboard) return navigator.clipboard.writeText(text)
  const area = document.createElement('textarea')
  area.value = text
  area.style.position = 'fixed'
  document.body.append(area)
  area.select()
  const done = document.execCommand('copy')
  area.remove()
  if (!done) throw new Error('copy')
}

const popup = new maplibregl.Popup({ maxWidth: '280px', focusAfterOpen: false })
function showPopup (lngLat, title, lines) {
  const box = document.createElement('div')
  const strong = document.createElement('strong')
  strong.textContent = title
  const at = coordinates(lngLat)
  box.append(strong, ...[...lines, at].filter(Boolean).map(text => {
    const small = document.createElement('small')
    small.textContent = text
    return small
  }))

  const actions = document.createElement('div')
  actions.className = 'actions'
  const copyButton = document.createElement('button')
  copyButton.type = 'button'
  copyButton.textContent = 'Chép tọa độ'
  copyButton.onclick = () => copy(at).then(() => { copyButton.textContent = 'Đã chép' }, () => { copyButton.textContent = 'Không chép được' })
  const report = document.createElement('a')
  report.textContent = 'Báo sai'
  report.target = '_blank'
  report.rel = 'noopener'
  // Opens a form on GitHub. Nothing is sent before the user submits it there.
  report.href = `${ISSUES}?${new URLSearchParams({ template: 'wrong-place.yml', title: `Địa điểm sai: ${title}`, place: [title, ...lines].filter(Boolean).join(', '), location: at })}`
  actions.append(copyButton, report)
  box.append(actions)
  popup.setLngLat(lngLat).setDOMContent(box).addTo(map)
}
popup.on('close', () => drawOutline(null))

// Measure: every click adds a point
const measurePanel = document.querySelector('#measure')
let measuring = null
const metres = m => m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toLocaleString('vi', { maximumFractionDigits: m < 1e5 ? 2 : 0 })} km`
function drawMeasure () {
  const points = measuring || []
  draw('measure', [
    ...(points.length > 1 ? [feature({ type: 'LineString', coordinates: points.map(p => p.toArray()) })] : []),
    ...points.map(p => feature({ type: 'Point', coordinates: p.toArray() }))
  ])
  const total = points.slice(1).reduce((sum, p, i) => sum + p.distanceTo(points[i]), 0)
  measurePanel.hidden = !measuring
  measurePanel.querySelector('output').textContent = points.length > 1 ? metres(total) : 'Bấm lên bản đồ để đo'
}
function measure (on) {
  measuring = on ? [] : null
  measureButton.setAttribute('aria-pressed', on)
  map.getCanvas().style.cursor = on ? 'crosshair' : ''
  if (on) { popup.remove(); map.doubleClickZoom.disable() } else map.doubleClickZoom.enable()
  drawMeasure()
}
const measureButton = addButton('measure-button', 'Đo khoảng cách', '<path d="M1 12.5 12.5 1 17 5.5 5.5 17zM4 11l1.5 1.5M6.5 8.5 9 11M9 6l1.5 1.5M11.5 3.5 14 6" fill="none" stroke-width="1.4"/>', () => measure(!measuring))
measurePanel.querySelector('[data-action=undo]').onclick = () => { measuring.pop(); drawMeasure() }
measurePanel.querySelector('[data-action=close]').onclick = () => measure(false)
window.addEventListener('keydown', e => { if (e.key === 'Escape' && measuring) measure(false) })

/** The named thing under the pointer: a point, or the name of a road, a river, an island. */
function thingAt ({ x, y }) {
  const layers = map.getStyle().layers.filter(l => l.type === 'symbol' && (l.id === 'sovereignty-island' ||
    ['poi', 'aerodrome_label', 'transportation_name', 'waterway', 'water_name'].includes(l['source-layer']))).map(l => l.id)
  for (const { geometry, properties, sourceLayer } of map.queryRenderedFeatures([[x - 4, y - 4], [x + 4, y + 4]], { layers })) {
    const name = properties.label || properties['name:vi'] || properties.name
    if (!name) continue
    return {
      name: name.replace(/\n/g, ' '),
      type: properties.label ? 'Đảo, đá' : describe(sourceLayer, properties),
      at: geometry.type === 'Point' ? new maplibregl.LngLat(...geometry.coordinates) : null
    }
  }
}

// Click: a place, or else which commune and province
let request = 0
map.on('click', async ({ lngLat, point }) => {
  if (measuring) { measuring.push(lngLat); return drawMeasure() }
  const id = ++request
  const [marker] = map.queryRenderedFeatures(point, { layers: ['nearby'] })
  if (marker) return open(shownNearby[marker.properties.i])
  closeResults()
  const thing = thingAt(point)
  if (thing) {
    const at = thing.at || lngLat
    const unit = await places.locate(at.lng, at.lat).catch(() => null)
    if (id !== request) return
    showPopup(at, thing.name, [thing.type, unit && `${unit.commune}, ${unit.province}`])
    return drawOutline(null)
  }
  let found
  try { found = await places.locate(lngLat.lng, lngLat.lat) } catch {
    if (id === request) showPopup(lngLat, 'Không tải được dữ liệu địa giới', [])
    return
  }
  if (id !== request) return
  showPopup(lngLat, found ? found.commune : 'Ngoài địa giới cấp xã', [found?.province])
  drawOutline(found?.geometry || null)
})

// Search
const input = document.querySelector('#search input')
const list = document.querySelector('#results')
let shown = []
let selected = -1

function closeResults () {
  shown = []
  selected = -1
  list.replaceChildren()
  input.setAttribute('aria-expanded', 'false')
  input.removeAttribute('aria-activedescendant')
}

function select (i) {
  selected = i
  ;[...list.children].forEach((li, n) => li.setAttribute('aria-selected', n === i))
  if (i < 0) return input.removeAttribute('aria-activedescendant')
  input.setAttribute('aria-activedescendant', list.children[i].id)
  list.children[i].scrollIntoView({ block: 'nearest' })
}

const area = p => [p.commune, p.province].filter(x => x && x !== p.name).join(', ')
const isCommune = p => p.type === 'Xã, phường, đặc khu'
const isProvince = p => p.type === 'Tỉnh, thành phố'
// The name of a commune or province already says what it is.
const details = p => [isCommune(p) || isProvince(p) || p.type === p.name ? '' : p.type, isProvince(p) ? '' : area(p)].filter(Boolean)

function showResults (found) {
  closeResults()
  shown = found
  list.replaceChildren(...found.map((p, i) => {
    const li = document.createElement('li')
    li.id = `result-${i}`
    li.setAttribute('role', 'option')
    const small = document.createElement('small')
    small.textContent = [p.distance === undefined ? '' : metres(p.distance), ...details(p)].filter(Boolean).join(' · ')
    li.append(p.name, small)
    li.onclick = () => open(p)
    return li
  }))
  if (!found.length) showMessage('Không tìm thấy')
  input.setAttribute('aria-expanded', 'true')
}

function showMessage (text) {
  const li = document.createElement('li')
  li.className = 'empty'
  li.textContent = text
  list.replaceChildren(li)
}

async function open (p) {
  const id = ++request
  closeResults()
  if (p.distance === undefined) input.value = p.name
  input.blur()
  const at = new maplibregl.LngLat(p.lon, p.lat)
  showPopup(at, p.name, details(p))
  drawOutline(null)
  if (p.type === 'Tọa độ') {
    const unit = await places.locate(p.lon, p.lat).catch(() => null)
    if (id !== request) return
    if (unit) showPopup(at, unit.commune, [unit.province])
  }
  if (isCommune(p)) {
    const unit = await places.locate(p.lon, p.lat).catch(() => null)
    if (id !== request) return
    if (unit?.geometry && unit.commune === p.name) {
      const bounds = new maplibregl.LngLatBounds()
      unit.geometry.coordinates.flat(2).forEach(c => bounds.extend(c))
      drawOutline(unit.geometry)
      map.fitBounds(bounds, { padding: 60, maxZoom: 14 })
      return
    }
  }
  const zoom = { 'Tỉnh, thành phố': 9, 'Xã, phường, đặc khu': 9, 'Quần đảo': 7, 'Đảo, đá': 11, 'Khu dân cư': 13, 'Số nhà': 17 }[p.type] || 15.5
  map.flyTo({ center: at, zoom: p.distance === undefined ? zoom : Math.max(zoom, map.getZoom()) })
}

// Nearby: the closest places of a kind around the middle of the map, again after the user moves it
const kinds = document.querySelector('#kinds')
let kind = null
let shownNearby = []

async function showNearby (fit) {
  const id = ++request
  if (map.getZoom() < 9) { closeResults(); draw('nearby', []); return showMessage('Phóng to tới nơi cần tìm') }
  let found
  try { found = await places.nearby(kind, map.getCenter().toArray()) } catch {
    if (id === request) { closeResults(); showMessage('Không tải được dữ liệu tìm kiếm') }
    return
  }
  if (id !== request) return
  shownNearby = found
  showResults(found)
  if (!found.length) showMessage('Không có trong vòng 30 km')
  draw('nearby', found.map((p, i) => feature({ type: 'Point', coordinates: [p.lon, p.lat] }, { i })))
  if (!fit || !found.length) return
  const bounds = new maplibregl.LngLatBounds()
  found.slice(0, 5).forEach(p => bounds.extend([p.lon, p.lat]))
  bounds.extend(map.getCenter())
  map.fitBounds(bounds, { padding: 80, maxZoom: Math.max(map.getZoom(), 15) })
}

function chooseKind (id) {
  kind = id
  for (const b of kinds.querySelectorAll('[data-kind]')) b.setAttribute('aria-pressed', b.dataset.kind === kind)
  showAllKinds(false)
  if (kind) { input.value = ''; popup.remove(); return showNearby(true) }
  request++
  closeResults()
  shownNearby = []
  draw('nearby', [])
}

const more = document.createElement('button')
more.type = 'button'
more.className = 'more'
more.onclick = () => showAllKinds(!kinds.classList.contains('open'))
function showAllKinds (open) {
  kinds.classList.toggle('open', open)
  more.textContent = open ? 'Thu gọn' : 'Thêm'
  more.setAttribute('aria-expanded', open)
}
showAllKinds(false)

places.kinds().then(list => {
  kinds.append(...list.map(({ id, label }) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = label
    button.dataset.kind = id
    button.setAttribute('aria-pressed', 'false')
    button.onclick = () => chooseKind(kind === id ? null : id)
    return button
  }), more)
}, () => { kinds.hidden = true })
// `originalEvent`: moved by hand, not by this page.
map.on('moveend', e => { if (kind && e.originalEvent && !measuring) showNearby(false) })

let typing
input.addEventListener('input', () => {
  clearTimeout(typing)
  if (kind) chooseKind(null)
  const id = ++request
  if (!input.value.trim()) return closeResults()
  const point = parseCoordinates(input.value)
  if (point) return showResults([{ name: coordinates(new maplibregl.LngLat(...point)), type: 'Tọa độ', lon: point[0], lat: point[1] }])
  typing = setTimeout(async () => {
    const near = map.getZoom() > 8 ? map.getCenter().toArray() : null
    try {
      const found = await places.search(input.value, { near })
      if (id === request) showResults(found)
    } catch {
      if (id === request) { closeResults(); showMessage('Không tải được dữ liệu tìm kiếm') }
    }
  }, 150)
})
input.addEventListener('keydown', e => {
  if (e.key === 'Escape') return closeResults()
  if (!shown.length || e.isComposing) return
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    select((selected + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length)
  } else if (e.key === 'Enter') open(shown[Math.max(selected, 0)])
})
