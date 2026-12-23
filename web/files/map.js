/* global maplibregl */
import { VnPlaces } from './vn-places.js'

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

// The credits fold into the "i" button after five seconds or when the map moves, not before:
// https://osmfoundation.org/wiki/Licence/Attribution_Guidelines
const foldCredits = () => document.querySelector('.maplibregl-ctrl-attrib').classList.remove('maplibregl-compact-show')
map.once('load', () => {
  const timer = setTimeout(foldCredits, 5000)
  map.once('movestart', () => { clearTimeout(timer); foldCredits() })
})

// Light and dark
map.addControl({
  onAdd () {
    const box = document.createElement('div')
    box.className = 'maplibregl-ctrl maplibregl-ctrl-group'
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'theme-button'
    button.title = 'Đổi nền sáng, tối'
    button.setAttribute('aria-label', button.title)
    button.innerHTML = '<svg width="18" height="18" viewBox="0 0 18 18"><path d="M9 1a8 8 0 1 0 0 16A8 8 0 0 0 9 1zm0 14.4V2.6a6.4 6.4 0 0 1 0 12.8z"/></svg>'
    button.onclick = () => {
      root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark'
      try { localStorage.setItem('theme', root.dataset.theme) } catch {}
      map.setStyle(styleUrl())
    }
    box.append(button)
    return box
  },
  onRemove () {}
})

// Outline of the commune last clicked or searched for. A style change drops it, so it is added again.
let outline = null
function drawOutline (geometry) {
  outline = geometry
  const data = { type: 'FeatureCollection', features: geometry ? [{ type: 'Feature', properties: {}, geometry }] : [] }
  const source = map.getSource('outline')
  if (source) return source.setData(data)
  map.addSource('outline', { type: 'geojson', data })
  map.addLayer({ id: 'outline', type: 'line', source: 'outline', paint: { 'line-color': '#d9480f', 'line-width': 2 } })
}
map.on('style.load', () => drawOutline(outline))

const popup = new maplibregl.Popup({ maxWidth: '280px', focusAfterOpen: false })
function showPopup (lngLat, title, lines) {
  const box = document.createElement('div')
  const strong = document.createElement('strong')
  strong.textContent = title
  box.append(strong, ...lines.filter(Boolean).map(text => {
    const small = document.createElement('small')
    small.textContent = text
    return small
  }))
  popup.setLngLat(lngLat).setDOMContent(box).addTo(map)
}
popup.on('close', () => { if (map.getSource('outline')) drawOutline(null) })
const coordinates = ({ lng, lat }) => `${lat.toFixed(5)}, ${lng.toFixed(5)}`

// Click: which commune and province
let request = 0
map.on('click', async ({ lngLat }) => {
  const id = ++request
  closeResults()
  let found
  try { found = await places.locate(lngLat.lng, lngLat.lat) } catch {
    if (id === request) showPopup(lngLat, 'Không tải được dữ liệu địa giới', [coordinates(lngLat)])
    return
  }
  if (id !== request) return
  showPopup(lngLat, found ? found.commune : 'Ngoài địa giới cấp xã', [found?.province, coordinates(lngLat)])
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
const details = p => [isCommune(p) || isProvince(p) ? '' : p.type, isProvince(p) ? '' : area(p)].filter(Boolean)

function showResults (found) {
  closeResults()
  shown = found
  list.replaceChildren(...found.map((p, i) => {
    const li = document.createElement('li')
    li.id = `result-${i}`
    li.setAttribute('role', 'option')
    const small = document.createElement('small')
    small.textContent = details(p).join(' · ')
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
  input.value = p.name
  input.blur()
  const at = new maplibregl.LngLat(p.lon, p.lat)
  showPopup(at, p.name, [...details(p), coordinates(at)])
  drawOutline(null)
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
  const zoom = { 'Tỉnh, thành phố': 9, 'Xã, phường, đặc khu': 9, 'Quần đảo': 7, 'Đảo, đá': 11, 'Khu dân cư': 13 }[p.type] || 15.5
  map.flyTo({ center: at, zoom })
}

let typing
input.addEventListener('input', () => {
  clearTimeout(typing)
  const id = ++request
  if (!input.value.trim()) return closeResults()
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
