#!/usr/bin/env node
// Stand-ins for the map and the add-ons, to test the demo page in seconds, without Docker or data.
// The answers have the shape of the real ones, not their content.
//
//   node addons/tests/fake_services.mjs <directory with maplibre-gl.js and maplibre-gl.css>
//
// then http://localhost:8090. check_demo_faults.mjs uses it too, to make services slow or broken.
import { readFile } from 'node:fs/promises'
import http from 'node:http'
import { extname, join, normalize } from 'node:path'
import { fileURLToPath } from 'node:url'

const WWW = fileURLToPath(new URL('../demo/www', import.meta.url))
const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript' }
const PORTS = { map: 8080, search: 8081, routing: 8082, features: 8083, tiles: 8084, terrain: 8085, demo: 8090 }

const HOANG_SA = 'Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam'
const collection = features => ({ type: 'FeatureCollection', features })
const feature = (geometry, properties = {}) => ({ type: 'Feature', properties, geometry })

/** [[lon, lat]] to the encoded polyline of Valhalla. */
function encode (coordinates) {
  let text = ''
  let previous = [0, 0]
  for (const [lon, lat] of coordinates) {
    const now = [Math.round(lat * 1e6), Math.round(lon * 1e6)]
    for (const axis of [0, 1]) {
      const delta = now[axis] - previous[axis]
      let value = delta < 0 ? ~(delta << 1) : delta << 1
      for (; value >= 32; value >>= 5) text += String.fromCharCode((32 | (value & 31)) + 63)
      text += String.fromCharCode(value + 63)
    }
    previous = now
  }
  return text
}

const tileJson = (request, layer) => /\/\d+\/\d+\/\d+$/.test(request.pathname)
  ? { status: 204 }
  : { json: { tilejson: '3.0.0', tiles: [`${request.origin}${request.pathname}/{z}/{x}/{y}`], minzoom: 0, maxzoom: 11, vector_layers: layer ? [{ id: layer, fields: {} }] : undefined } }

/** What each service answers: { json, status } or { file }. */
const answers = {
  search ({ pathname }) {
    if (pathname === '/status') return { json: { status: 0, message: 'OK' } }
    if (pathname === '/reverse') return { json: { display_name: HOANG_SA } }
    return { json: [{ display_name: `Quần đảo Hoàng Sa, ${HOANG_SA}`, lat: '16.35', lon: '112.05', boundingbox: ['15.5', '17.3', '110.9', '113.2'] }] }
  },
  routing ({ pathname, searchParams }) {
    if (pathname === '/status') return { json: { version: '3.9.3' } }
    const { locations } = JSON.parse(searchParams.get('json'))
    const points = locations.map(({ lon, lat }) => [lon, lat])
    if (pathname === '/route') {
      const middle = [points[1][0], points[0][1]]
      return { json: { trip: { summary: { length: 12.3, time: 1900 }, legs: [{ shape: encode([points[0], middle, points[1]]), maneuvers: [{ instruction: 'Lái xe về hướng đông.' }, { instruction: 'Bạn đã đến nơi.' }] }] } } }
    }
    const [[x, y]] = points
    return { json: collection([feature({ type: 'Polygon', coordinates: [[[x - 0.1, y - 0.1], [x + 0.1, y - 0.1], [x, y + 0.1], [x - 0.1, y - 0.1]]] })]) }
  },
  features: () => ({ json: { collections: [], features: [feature(null, { commune: 'Đặc khu Hoàng Sa', province: 'Thành phố Đà Nẵng', country: 'Việt Nam' })] } }),
  tiles: request => tileJson(request, request.pathname.split('/')[1]),
  terrain: request => tileJson(request, request.pathname.startsWith('/contours') && 'contour')
}

/**
 * Starts everything. `replace` can be filled at any time, for example
 * replace.search = request => ({ status: 500 }), or ({ delay: 1000 }) to be slow, or ({ hang: true }) to cut the connection.
 */
export async function startServices (maplibre, { offset = 0, off = [] } = {}) {
  const replace = {}
  const ports = Object.fromEntries(Object.entries(PORTS).map(([name, port]) => [name, port + offset]))
  answers.map = ({ pathname }) => {
    if (pathname.startsWith('/files/')) return { status: 404 }
    if (!pathname.startsWith('/styles/')) return { file: join(maplibre, normalize(pathname)) }
    return { json: { version: 8, sources: { none: { type: 'geojson', data: collection([]) } }, layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#dfe9ec' } }, { id: 'label', type: 'symbol', source: 'none' }] } }
  }
  answers.demo = ({ pathname }) => pathname === '/config.js' && offset
    ? { text: `window.SERVICES = ${JSON.stringify(Object.fromEntries(Object.entries(ports).map(([name, port]) => [name, `http://localhost:${port}`])))}` }
    : { file: join(WWW, normalize(pathname === '/' ? '/index.html' : pathname)) }

  const servers = Object.keys(ports).filter(name => !off.includes(name)).map(name => http.createServer(async (incoming, response) => {
    const request = new URL(incoming.url, `http://localhost:${ports[name]}`)
    const normal = answers[name](request)
    const { delay = 0, status = 200, hang, json, text, file } = { ...normal, ...replace[name]?.(request) }
    await new Promise(resolve => setTimeout(resolve, delay))
    if (hang) return response.destroy()
    let body = text ?? (json === undefined ? '' : JSON.stringify(json))
    let type = 'application/json'
    if (file || text) type = TYPES[extname(file ?? request.pathname)] ?? 'application/octet-stream'
    if (file) body = await readFile(file).catch(() => null)
    response.writeHead(body === null ? 404 : status, { 'content-type': type, 'access-control-allow-origin': '*' })
    response.end(body)
  }).listen(ports[name]))
  await Promise.all(servers.map(server => new Promise((resolve, reject) => { server.once('listening', resolve); server.once('error', reject) })))
  return { url: `http://localhost:${ports.demo}`, replace, close: () => servers.forEach(server => { server.close(); server.closeAllConnections() }) }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!process.argv[2]) { console.error('Usage: fake_services.mjs <directory with maplibre-gl.js>'); process.exit(1) }
  console.log((await startServices(process.argv[2], { off: (process.env.OFF ?? '').split(',') })).url)
}
