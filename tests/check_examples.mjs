#!/usr/bin/env node
// Open the pages of examples/ in a headless Chrome, with stand-ins for the map and the add-ons. The libraries
// come from the CDN, so a wrong version or integrity hash fails here. See addons/tests/chrome.mjs for Chrome.
//
//   CHROME=/path/to/chrome node tests/check_examples.mjs <image directory> [address of the running React example]
//
// Uses ports 8080, 8082 and 8083. Exits with 1 on failure.
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { deflateSync } from 'node:zlib'
import { check, finish, sleep, startChrome } from '../addons/tests/chrome.mjs'
import { startServices } from '../addons/tests/fake_services.mjs'

const [images, react] = process.argv.slice(2)
if (!images) { console.error('Usage: check_examples.mjs <image directory> [address of the React example]'); process.exit(1) }
const path = relative => fileURLToPath(new URL(relative, import.meta.url))

const COVERAGE = { west: 100, south: 4, east: 118.8, north: 24.5 }
const LINKS = ['https://openmaptiles.org/', 'https://www.openstreetmap.org/copyright', 'https://github.com/DoTuanAnh2k1/vn-basemap']
const NAMES = '© OpenMapTiles, OpenStreetMap, chronical'

// ---------- Stand-ins ----------

/** A grey tile with a visible edge. */
function png (size) {
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data])
    let crc = ~0
    for (const byte of body) {
      crc ^= byte
      for (let i = 0; i < 8; i++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1
    }
    const length = Buffer.alloc(4)
    const sum = Buffer.alloc(4)
    length.writeUInt32BE(data.length)
    sum.writeUInt32BE(~crc >>> 0)
    return Buffer.concat([length, body, sum])
  }
  const header = Buffer.alloc(13)
  header.writeUInt32BE(size, 0)
  header.writeUInt32BE(size, 4)
  header.set([8, 0], 8) // 8 bits, grey
  const rows = Buffer.alloc(size * (size + 1))
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) rows[y * (size + 1) + x + 1] = x && y ? 225 : 150
  return Buffer.concat([Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'), chunk('IHDR', header), chunk('IDAT', deflateSync(rows)), chunk('IEND', Buffer.alloc(0))])
}
const tile = join(mkdtempSync(join(tmpdir(), 'examples-')), 'tile.png')
writeFileSync(tile, png(256))

const attribution = '© ' + LINKS.map((link, i) => `<a href="${link}" target="_blank">${['OpenMapTiles', 'OpenStreetMap', 'chronical'][i]}</a>`).join(', ')
const style = name => ({
  version: 8,
  name,
  sources: {
    tiles: { type: 'raster', tiles: [`http://localhost:8080/styles/${name}/{z}/{x}/{y}.png`], tileSize: 256, attribution },
    none: { type: 'geojson', data: { type: 'FeatureCollection', features: [] } }
  },
  layers: [{ id: 'tiles', type: 'raster', source: 'tiles' }, { id: 'label', type: 'symbol', source: 'none' }]
})
const square = (x, y, r) => [[[x - r, y - r], [x + r, y - r], [x + r, y + r], [x - r, y + r], [x - r, y - r]]]
const places = {
  '/files/search/index.json': { words: { da: ['0', 9], nang: ['0', 9] }, types: ['Tỉnh, thành phố'], admin: [['Phường Hải Châu', 'Thành phố Đà Nẵng'], ['', ''], ['', '']] },
  '/files/search/0.json': Object.fromEntries(['da', 'nang'].map(word => [word, [['Thành phố Đà Nẵng', 0, 108.2208, 16.0678, 0, 50]]])),
  '/files/admin/index.json': { step: 1, group: 100, cells: ['108_16'] },
  '/files/admin/108_16.json': [[0, [square(108.5, 16.5, 0.5)]]],
  '/files/outline/0.json': { 0: [square(108.5, 16.5, 0.5)] }
}

const services = await startServices('.', { off: ['search', 'tiles', 'terrain', 'demo'] })
let requests = []
let missing = [] // paths the map does not have, like an older release
services.replace.map = ({ pathname }) => {
  requests.push(pathname)
  if (missing.some(prefix => pathname.startsWith(prefix))) return { status: 404, json: {} }
  if (pathname === '/files/vn-places.js') return { status: 200, file: path('../web/files/vn-places.js') }
  if (places[pathname]) return { status: 200, json: places[pathname] }
  if (pathname.endsWith('.png')) return { file: tile }
  if (pathname.endsWith('/style.json')) return { json: style(pathname.split('/')[2]) }
}
services.replace.routing = ({ searchParams }) => {
  const { locations, format, shape_format: shape } = JSON.parse(searchParams.get('json'))
  if (format !== 'osrm' || shape !== 'geojson') return { status: 400, json: {} }
  return { json: { code: 'Ok', routes: [{ distance: 6230, duration: 780, geometry: { type: 'LineString', coordinates: locations.map(({ lon, lat }) => [lon, lat]) } }] } }
}
services.replace.features = () => ({ json: { type: 'FeatureCollection', features: [{ type: 'Feature', properties: { full_name: 'Đặc khu Hoàng Sa' }, geometry: { type: 'Polygon', coordinates: square(112, 16.5, 1) } }] } })

// ---------- Checks ----------

let chrome
const page = name => pathToFileURL(path(`../examples/${name}.html`)).href

/** Opens an address and waits for the first tile. */
async function open (name, address, credit) {
  requests = []
  chrome.errors.length = 0
  await chrome.open('about:blank')
  await chrome.open(address)
  const opened = Date.now()
  check(await chrome.until(`document.querySelector('${credit}')?.innerText.includes('chronical')`, 30), `${name}: opens`)
  for (let i = 0; i < 40 && !requests.some(r => /^\/styles\/vn\/\d+\/\d+\/\d+(@2x)?\.png$/.test(r)); i++) await sleep(250)
  check(requests.some(r => /^\/styles\/vn\/\d+\/\d+\/\d+(@2x)?\.png$/.test(r)), `${name}: asks for tiles`)
  return opened
}

/** The credits, when a visitor can read them: folded or covered ones do not count. */
const visibleCredits = credit => chrome.run(`(() => {
  const box = document.querySelector('${credit}')
  const links = [...box.querySelectorAll('a')].filter(a => {
    const { left, top, width, height } = a.getBoundingClientRect()
    return a.checkVisibility() && width > 0 && a.contains(document.elementFromPoint(left + width / 2, top + height / 2))
  })
  return { links: links.map(a => a.href), text: box.innerText.replace(/\\s+/g, ' ') }
})()`)

async function checkCredits (name, credit) {
  const { links, text } = await visibleCredits(credit)
  check(JSON.stringify(links) === JSON.stringify(LINKS) && text.includes(NAMES), `${name}: credits are visible: ${text}`)
}

/** Still there after 4.5 seconds, folded after 6. */
async function checkFolding (name, credit, opened) {
  await sleep(opened + 4500 - Date.now())
  await checkCredits(`${name} after 4.5 s`, credit)
  await sleep(1500)
  check((await visibleCredits(credit)).links.length === 0, `${name}: credits fold after 5 seconds`)
}

async function drag (dx, dy) {
  const mouse = (type, x, y) => chrome.send('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: 1, clickCount: 1 })
  await mouse('mousePressed', 600, 600)
  for (let i = 1; i <= 10; i++) { await mouse('mouseMoved', 600 + dx * i / 10, 600 + dy * i / 10); await sleep(20) }
  await mouse('mouseReleased', 600 + dx, 600 + dy)
  await sleep(1500)
}

const zoomOut = async () => {
  for (let i = 0; i < 15; i++) { await chrome.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: 600, y: 400, deltaX: 0, deltaY: 400 }); await sleep(100) }
  await sleep(1500)
}

/** `view`: JavaScript that gives [west, south, east, north] of the screen, `slack` in degrees. */
async function checkLimits (name, view, slack = 0.1) {
  await zoomOut()
  for (const [dx, dy] of [[550, 0], [-550, 0], [0, 350], [0, -550]]) {
    await drag(dx, dy)
    const [west, south, east, north] = await chrome.run(view)
    check(west >= COVERAGE.west - slack && south >= COVERAGE.south - slack && east <= COVERAGE.east + slack && north <= COVERAGE.north + slack,
      `${name}: stays in the coverage: ${[west, south, east, north].map(n => n.toFixed(1))}`)
  }
}

const noErrors = name => check(!chrome.errors.length, `${name}: no script error ${chrome.errors.join('\n')}`)
const text = selector => chrome.run(`document.querySelector('${selector}')?.innerText ?? ''`)
const belowLabels = layer => chrome.run(`(ids => ids.includes('${layer}') && ids.indexOf('${layer}') < ids.indexOf('label'))(map.getStyle().layers.map(l => l.id))`)
const MAPLIBRE = '.maplibregl-ctrl-attrib'
const MAPLIBRE_VIEW = 'map.getBounds().toArray().flat()'

try {
  chrome = await startChrome(images)

  // Leaflet can show more than the coverage on a wide screen: there the middle of the screen stays inside.
  let opened = await open('leaflet', page('leaflet'), '.leaflet-control-attribution')
  await checkCredits('leaflet', '#credit')
  check((await text('.leaflet-popup')).includes('Đà Nẵng'), 'leaflet: popup')
  await chrome.shot('leaflet')
  await checkFolding('leaflet', '#credit', opened)
  await checkLimits('leaflet', '(({ lng, lat }) => [lng, lat, lng, lat])(map.getCenter())')
  check(await chrome.run('map.getZoom()') === 5, 'leaflet: does not zoom out further than 5')
  noErrors('leaflet')

  opened = await open('openlayers', page('openlayers'), '.ol-attribution')
  await checkCredits('openlayers', '.ol-attribution')
  check((await text('#popup')).includes('Đà Nẵng'), 'openlayers: popup')
  await chrome.shot('openlayers')
  await checkFolding('openlayers', '.ol-attribution', opened)
  await checkLimits('openlayers', 'ol.proj.transformExtent(map.getView().calculateExtent(), "EPSG:3857", "EPSG:4326")')
  noErrors('openlayers')

  opened = await open('maplibre', page('maplibre'), MAPLIBRE)
  await sleep(opened + 5500 - Date.now())
  await checkCredits('maplibre', MAPLIBRE)
  check((await text('.maplibregl-popup')).includes('Đà Nẵng'), 'maplibre: popup')
  check(await belowLabels('commune'), 'maplibre: own layer is below the labels')
  await chrome.click(700, 250, 1500)
  check(await chrome.run('document.querySelectorAll(".maplibregl-popup").length') === 0, 'maplibre: nothing outside the communes')
  await chrome.run('map.jumpTo({ center: [108.5, 16.5], zoom: 7 })')
  await chrome.click(600, 300, 1500)
  check((await chrome.run('document.body.innerText')).includes('Phường Hải Châu\nThành phố Đà Nẵng'), 'maplibre: commune of a click')
  await chrome.run('(input => { input.value = "da nan"; input.dispatchEvent(new Event("input")) })(document.querySelector("#search input"))')
  check(await chrome.until('document.querySelector("#results button")', 5), `maplibre: search finds ${await text('#results button')}`)
  await chrome.shot('maplibre')
  await chrome.run('document.querySelector("#results button").click()')
  await sleep(4000)
  check(await chrome.run('map.getZoom()') === 13, 'maplibre: goes to the result')
  await checkLimits('maplibre', MAPLIBRE_VIEW)
  noErrors('maplibre')

  // Release 2026.1222.1811 has neither the place search nor the dark style.
  missing = ['/files/', '/styles/vn-dark/']
  await open('maplibre on an older map', page('maplibre'), MAPLIBRE)
  check(await chrome.until('document.querySelector("#search input").disabled', 5), 'maplibre on an older map: search is off')
  await chrome.click(700, 300)
  noErrors('maplibre on an older map')
  missing = []

  await open('directions', page('directions'), MAPLIBRE)
  await checkCredits('directions', MAPLIBRE)
  check(await chrome.until('document.getElementById("status").textContent === "6.2 km, 13 phút đi xe máy"', 10), `directions: ${await text('#status')}`)
  check(await belowLabels('route'), 'directions: route is below the labels')
  await chrome.shot('directions')
  await checkLimits('directions', MAPLIBRE_VIEW)
  noErrors('directions')

  await open('geojson-layer', page('geojson-layer'), MAPLIBRE)
  await checkCredits('geojson-layer', MAPLIBRE)
  check(await belowLabels('communes') && await belowLabels('communes-line'), 'geojson-layer: own layers are below the labels')
  await sleep(1000)
  const [x, y] = await chrome.run('(({ x, y }) => [x, y])(map.project([112, 16.5]))')
  await chrome.click(x, y, 1000)
  check((await text('.maplibregl-popup')).includes('Đặc khu Hoàng Sa'), 'geojson-layer: popup')
  await chrome.shot('geojson-layer')
  await checkLimits('geojson-layer', MAPLIBRE_VIEW)
  noErrors('geojson-layer')

  if (react) {
    await open('react', react, MAPLIBRE)
    await sleep(1000)
    await checkCredits('react', MAPLIBRE)
    check((await text('.maplibregl-popup')).includes('Đà Nẵng'), 'react: popup')
    // The development build of React runs the effects twice.
    check(await chrome.run('document.querySelectorAll("canvas").length + document.querySelectorAll(".maplibregl-marker").length') === 2, 'react: one map and one marker')
    check(!requests.some(r => r.startsWith('/styles/vn-dark/')), 'react: starts light')
    await chrome.shot('react')
    missing = ['/styles/vn-dark/']
    await chrome.run('document.querySelector("#root > button").click()')
    await sleep(1500)
    await checkCredits('react without the dark style', MAPLIBRE)
    missing = []
    await chrome.run('document.querySelector("#root > button").click()')
    await sleep(1000)
    await chrome.run('document.querySelector("#root > button").click()')
    await sleep(1500)
    check(requests.some(r => /^\/styles\/vn-dark\/\d+\//.test(r)), 'react: switches to the dark style')
    check(await chrome.run('document.querySelectorAll(".maplibregl-marker").length') === 1, 'react: marker survives the switch')
    requests = []
    await zoomOut()
    // The page does not share its map: the tiles it asks for tell where it looks.
    await drag(550, 0)
    await drag(0, -550)
    const seen = requests.map(r => r.match(/(\d+)\/(\d+)\/\d+\.png$/)).filter(Boolean).map(([, z, x]) => ({ z, west: x / 2 ** z * 360 - 180, east: (+x + 1) / 2 ** z * 360 - 180 }))
    check(seen.length && seen.every(({ z, west, east }) => z >= 5 && west < COVERAGE.east && east > COVERAGE.west), 'react: only asks for tiles of the coverage')
    noErrors('react')
  }
} catch (error) {
  check(false, error.stack)
} finally {
  await chrome?.close()
  services.close()
}
finish()
