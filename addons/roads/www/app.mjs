import { library } from './library.mjs'
import { liveGPS } from './live.mjs'
import { preview } from './preview.mjs'
import { group, alerts, invalidateAlerts, parseGeoJSON } from './model.mjs'

const $ = id => document.getElementById(id)
const colors = { issues: '#db4531', signs: '#00846d', roads: '#315c99', gps: '#dc8714', matched: '#8051bf', alerts: '#c53079' }
const names = Object.fromEntries(Array.from($('filter').options, o => [o.value, o.text]))
const fields = [
  ['traffic_sign', 'Mã biển', 'sign'], ['maxspeed', 'Tốc độ', 'speed'],
  ['category', 'Loại (speed_camera cho camera)'], ['direction', 'Hướng biển'], ['heading', 'Hướng xe (°)'],
  ['way_id', 'ID đường'], ['to_way_id', 'ID đường đến'], ['applies_to', 'Phương tiện'],
  ['access', 'Quyền đi'], ['access:conditional', 'Điều kiện truy cập'], ['restriction', 'Hạn chế rẽ'],
  ['restriction:conditional', 'Hạn chế rẽ theo giờ'], ['maxspeed:conditional', 'Tốc độ theo giờ']
]
for (const [key, label, id = key] of fields) {
  const el = document.createElement('label')
  el.textContent = label
  if (label.length > 18) el.className = 'wide'
  const input = document.createElement('input')
  input.id = id
  el.append(input)
  $('fields').append(el)
}
let rows = [], visible = [], events = [], selected, map, timer, adding = false, dirty = false
const status = text => { $('status').textContent = text }
const labels = new Map(Object.entries({
  speed_camera: 'Camera tốc độ', traffic_sign: 'Biển báo', turn_restriction: 'Hạn chế rẽ',
  possible_gap: 'Hai nút gần nhau chưa nối', possible_crossing: 'Giao cắt thiếu nút',
  isolated_component: 'Cụm đường cô lập', duplicate_road: 'Đường trùng', traffic_signals: 'Đèn giao thông',
  road_rules: 'Quy tắc trên đường', no_left_turn: 'Cấm rẽ trái', no_right_turn: 'Cấm rẽ phải'
}))
const message = p => (p.stale ? 'Cần tính lại · ' : '') + p.message.replace('Review: ', 'Cần xác minh · ').replace('Speed camera', 'Camera tốc độ')
  .replace('Access prohibited', 'Cấm lưu thông').replace('Simulated speed exceeds', 'Tốc độ mô phỏng vượt')
  .replace('Turn restriction: no_left_turn', 'Cấm rẽ trái').replace('Turn restriction: no_right_turn', 'Cấm rẽ phải')
const title = f => {
  const p = f.properties
  if (group(f) === 'alerts') return message(p)
  const key = String(p.code || p.traffic_sign || p.restriction || p.category || names[group(f)])
  return (labels.get(key) || key) + (p.maxspeed ? ' · ' + p.maxspeed : '') + (p.id ? ' · ' + p.id : '')
}
const position = f => f.geometry?.type === 'Point' ? f.geometry.coordinates : f.geometry?.coordinates[0]
const collection = features => ({ type: 'FeatureCollection', features })

function fit (features) {
  if (!map) return
  const bounds = new window.maplibregl.LngLatBounds()
  for (const f of features) {
    if (f.geometry?.type === 'LineString') f.geometry.coordinates.forEach(p => bounds.extend(p))
    else if (f.geometry) bounds.extend(position(f))
  }
  if (!bounds.isEmpty()) map.fitBounds(bounds, { padding: 38, maxZoom: 17, duration: 0 })
}

function diagram (f) {
  if (!map) preview($('diagram'), visible, f, row => colors[group(row)], edit)
}
new ResizeObserver(() => diagram(selected)).observe($('diagram'))

function highlight (f) {
  diagram(f)
  map?.getSource('selected').setData(collection(f?.geometry ? [{ type: 'Feature', properties: {}, geometry: f.geometry }] : []))
}

function render () {
  stopGPS()
  const query = $('query').value.trim().toLowerCase()
  visible = rows.filter(f => ($('filter').value === 'all' || group(f) === $('filter').value) &&
    (!$('state').value || (f.properties.review || 'open') === $('state').value) &&
    (!query || JSON.stringify(f.properties).toLowerCase().includes(query)))
  $('count').textContent = visible.length
  $('export').disabled = !rows.length
  $('results').replaceChildren()
  function page (start) {
    for (const f of visible.slice(start, start + 100)) {
      const btn = document.createElement('button')
      const dot = document.createElement('i')
      dot.style.background = colors[group(f)]
      const info = document.createElement('small')
      const p = f.properties
      info.textContent = [names[group(f)], p.osm_id, p.review === 'confirmed' ? 'Đã xác nhận' : p.review === 'dismissed' ? 'Đã loại trừ' : ''].filter(Boolean).join(' · ')
      btn.append(dot, title(f), info)
      btn.classList.toggle('active', f === selected)
      btn.onclick = () => {
        $('results').querySelector('.active')?.classList.remove('active')
        btn.classList.add('active')
        edit(f)
      }
      $('results').append(btn)
    }
    if (start + 100 < visible.length) {
      const next = document.createElement('button')
      next.textContent = 'Xem thêm'
      next.onclick = () => { next.remove(); page(start + 100) }
      $('results').append(next)
    }
  }
  page(0)
  map?.getSource('rows').setData(collection(visible.flatMap((f, row) => f.geometry
    ? [{ type: 'Feature', geometry: f.geometry, properties: { row, color: colors[group(f)] } }] : [])))
  highlight(selected)
  pause()
  events = alerts(visible)
  $('player').hidden = !events.length
  $('step').max = Math.max(0, events.length - 1)
  $('step').value = 0
  if (events.length) replay(false)
}

function close () {
  selected = null
  $('editor').hidden = true
  $('results').querySelector('.active')?.classList.remove('active')
  highlight(null)
}

function edit (f) {
  pause()
  selected = f
  const p = f.properties
  $('editor').hidden = false
  $('editor').scrollTop = 0
  $('title').textContent = title(f)
  $('location').textContent = position(f)?.slice(0, 2).map(n => n.toFixed(6)).join(', ') || 'Thiếu tọa độ'
  $('review').disabled = group(f) === 'alerts'
  $('review').value = typeof p.review === 'string' ? p.review : 'open'
  $('note').value = p.note || ''
  $('fields').hidden = !['signs', 'roads'].includes(group(f))
  for (const [key, , id = key] of fields) $(id).value = p[key] ?? ''
  $('properties').textContent = JSON.stringify(p, null, 2)
  $('josm').hidden = true
  if (['node', 'way', 'relation'].includes(p.osm_type) && /^[1-9]\d*$/.test(p.osm_id)) {
    $('josm').href = 'http://127.0.0.1:8111/load_object?objects=' + p.osm_type[0] + p.osm_id
    $('josm').hidden = false
  }
  map?.resize()
  fit([f])
  highlight(f)
}

$('editor').onsubmit = e => {
  e.preventDefault()
  const p = selected.properties
  const previous = { ...p }
  if (!$('review').disabled) {
    p.review = $('review').value
    delete p.reviewed
  }
  p.note = $('note').value.trim()
  if (!$('fields').hidden) {
    for (const [key, , id = key] of fields) {
      const value = $(id).value.trim()
      if (!value) delete p[key]
      else if (value !== String(p[key] ?? '')) p[key] = value
    }
  }
  const changed = previous.review !== p.review || fields.some(([key]) => previous[key] !== p[key])
  const stale = changed && group(selected) === 'signs' && rows.includes(selected) && invalidateAlerts(rows, selected)
  if (!rows.includes(selected)) rows.push(selected)
  dirty = true
  close()
  render()
  status(stale ? `Đã lưu. Cần tính lại ${stale} cảnh báo trước khi bật GPS.` : 'Đã lưu trong phiên. Lưu phiên bản hoặc xuất GeoJSON để giữ thay đổi.')
}
$('close').onclick = close
$('fit').onclick = () => fit(visible)
for (const id of ['filter', 'query', 'state']) $(id).oninput = () => { close(); render() }
$('add').onclick = () => {
  if (!map) {
    const text = window.prompt('Nhập kinh độ, vĩ độ của biển báo (WGS84)', '108.22, 16.06')
    if (!text) return
    const coordinates = text.trim().split(/[, ]+/).map(Number)
    const [x, y] = coordinates
    if (coordinates.length !== 2 || !(x >= 100 && x <= 118.8 && y >= 4 && y <= 24.5)) {
      return status('Cần tọa độ trong vùng bản đồ, ví dụ 108.22, 16.06.')
    }
    return edit({ type: 'Feature', properties: { category: 'traffic_sign' }, geometry: { type: 'Point', coordinates } })
  }
  close()
  adding = !adding
  map.getCanvas().style.cursor = adding ? 'crosshair' : ''
  status(adding ? 'Bấm lên bản đồ để đặt biển, bấm + Biển báo để hủy.' : '')
}

function pause () {
  clearInterval(timer)
  timer = null
  $('play').textContent = 'Phát'
}
function replay (focus) {
  const i = +$('step').value
  const f = events[i]
  const p = f.properties
  $('position').textContent = `${i + 1} / ${events.length}`
  $('alert').textContent = message(p) + (Number.isFinite(p.distance_m) ? ` · ${p.distance_m} m` : '')
  if (focus) { fit([f]); highlight(f) }
}
$('step').oninput = () => { pause(); replay(true) }
$('play').onclick = () => {
  if (timer) return pause()
  if (+$('step').value === events.length - 1) $('step').value = 0
  $('play').textContent = 'Tạm dừng'
  replay(true)
  timer = setInterval(() => {
    if (+$('step').value >= events.length - 1) return pause()
    $('step').stepUp()
    replay(true)
  }, 2000)
}

const stopGPS = liveGPS(() => rows, title, pause)
const resetLibrary = library(() => collection(rows), data => load(() => [data]), text => {
  dirty = false
  status(text)
})

async function load (read) {
  try {
    const data = (await read()).flatMap(parseGeoJSON)
    if (dirty && !confirm('Thay dữ liệu và bỏ thay đổi chưa xuất?')) return
    resetLibrary()
    rows = data
    dirty = false
    $('query').value = $('state').value = ''
    $('filter').value = 'all'
    close()
    render()
    fit(visible)
    status(rows.some(f => f.properties.sample) ? "Dữ liệu giả lập để thử, không dùng khi lái xe." : `Đã nhập ${rows.length} đối tượng.`)
    return true
  } catch (err) { status('Không thể nhập. ' + err.message) }
}
$('sample').onclick = () => load(async () => [await (await fetch('sample.geojson')).json()])
$('import').onclick = () => $('file').click()
$('file').onchange = () => {
  const files = Array.from($('file').files)
  if (files.length) load(() => Promise.all(files.map(async f => JSON.parse(await f.text()))))
  $('file').value = ''
}
$('export').onclick = () => {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(collection(rows))], { type: 'application/geo+json' }))
  link.download = 'roads.geojson'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
  dirty = false
}
window.onbeforeunload = e => { if (dirty) { e.preventDefault(); e.returnValue = '' } }

const base = location.protocol + '//' + location.hostname + ':8080'
const script = document.createElement('script')
script.src = base + '/maplibre-gl.js'
script.onerror = () => { $('offline').textContent = 'Sơ đồ tương đối · Chưa có bản đồ nền ở cổng 8080.' }
script.onload = () => {
  const view = new window.maplibregl.Map({
    container: 'map', style: base + '/styles/vn/style.json', center: [108.22, 16.06], zoom: 12,
    maxBounds: [[100, 4], [118.8, 24.5]], attributionControl: { compact: true }
  })
  view.on('error', () => { if (!map) script.onerror() })
  view.addControl(new window.maplibregl.NavigationControl())
  new ResizeObserver(() => view.resize()).observe($('map'))
  view.once('load', () => {
    $('offline').hidden = true
    $('diagram').hidden = true
    map = view
    for (const source of ['rows', 'selected']) {
      view.addSource(source, { type: 'geojson', data: collection([]) })
      const active = source === 'selected'
      const color = active ? '#112d29' : ['get', 'color']
      view.addLayer({ id: source + '-line', source, type: 'line', filter: ['==', '$type', 'LineString'],
        paint: { 'line-color': color, 'line-width': active ? 7 : 4, 'line-opacity': 0.78 } })
      view.addLayer({ id: source + '-point', source, type: 'circle', filter: ['==', '$type', 'Point'],
        paint: { 'circle-radius': active ? 10 : 6, 'circle-color': active ? 'transparent' : color,
          'circle-stroke-color': active ? '#112d29' : 'white', 'circle-stroke-width': 2 } })
    }
    view.on('click', e => {
      if (adding) {
        $('add').click()
        edit({ type: 'Feature', properties: { category: 'traffic_sign' }, geometry: { type: 'Point', coordinates: e.lngLat.toArray() } })
      } else {
        const hit = view.queryRenderedFeatures(e.point, { layers: ['rows-point', 'rows-line'] })[0]
        if (hit && visible[hit.properties.row]) edit(visible[hit.properties.row])
      }
    })
    render()
    fit(visible)
  })
}
document.head.append(Object.assign(document.createElement('link'), { rel: 'stylesheet', href: base + '/maplibre-gl.css' }), script)

if (location.search === '?demo') $('sample').click()

fetch('signs.json').then(r => r.json()).then(entries => {
  const list = document.createElement('datalist')
  list.id = 'sign-codes'
  for (const [code, text] of Object.entries(entries)) {
    list.append(new Option(text, 'VN:' + code))
    labels.set('VN:' + code, code + ' · ' + text)
    labels.set(code, code + ' · ' + text)
  }
  document.body.append(list)
  $('sign').setAttribute('list', list.id)
  if (rows.length && !timer && $('live').getAttribute('aria-pressed') !== 'true') render()
}).catch(() => { $('sign').placeholder = 'VN:P.127' })
