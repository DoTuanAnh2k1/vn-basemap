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
import { crc32, deflateSync } from 'node:zlib'

const WWW = fileURLToPath(new URL('../demo/www', import.meta.url))
const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript' }
const PORTS = { map: 8080, search: 8081, routing: 8082, features: 8083, tiles: 8084, terrain: 8085, address: 8086, imagery: 8089, demo: 8090 }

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

/** The address of the tiles is the one that Martin gives, also behind a proxy: src/srv/tiles/metadata.rs. */
const tileJson = ({ pathname, headers }, layer) => /\/\d+\/\d+\/\d+$/.test(pathname)
  ? { status: 204 }
  : { json: { tilejson: '3.0.0', tiles: [`${headers['x-forwarded-proto'] ?? 'http'}://${headers['x-forwarded-host'] ?? headers.host}${(headers['x-rewrite-url'] ?? pathname).split('?')[0]}/{z}/{x}/{y}`], minzoom: 0, maxzoom: 11, vector_layers: layer ? [{ id: layer, fields: {} }] : undefined } }

/** A tile of two colours, west and east. */
function picture (west, east) {
  const part = (name, data) => {
    const body = Buffer.concat([Buffer.from(name), data])
    const [size, sum] = [Buffer.alloc(4), Buffer.alloc(4)]
    size.writeUInt32BE(data.length)
    sum.writeUInt32BE(crc32(body))
    return Buffer.concat([size, body, sum])
  }
  const header = Buffer.from([0, 0, 1, 0, 0, 0, 1, 0, 8, 2, 0, 0, 0])
  const row = Buffer.from([0, ...Array(128).fill(west).flat(), ...Array(128).fill(east).flat()])
  return Buffer.concat([Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'), part('IHDR', header), part('IDAT', deflateSync(Buffer.concat(Array(256).fill(row)))), part('IEND', Buffer.alloc(0))])
}
// Land cover: trees in the west of each tile, crops in the east. No tile south of 9.6° N, as around An Bang.
const pictures = { landcover: picture([0, 100, 0], [240, 150, 255]), satellite: picture([20, 40, 60], [20, 40, 60]) }
function imagery (request) {
  const { json } = tileJson(request)
  if (json) return { json: { ...json, maxzoom: 14 } }
  const [name, z, , y] = request.pathname.slice(1).split('/')
  return Number(y) / 2 ** z > 0.473 ? { status: 204 } : { png: pictures[name] }
}

const unit = (commune, province, part = null, old = null) => ({ commune, commune_code: '00001', province, province_code: '01', address: `${commune}, ${province}`, part, old })
const known = {
  'Huyện Hoàng Sa, Đà Nẵng': ['exact', [unit('Đặc khu Hoàng Sa', 'Thành phố Đà Nẵng', null, 'Huyện Hoàng Sa, Thành phố Đà Nẵng')]],
  'Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa': ['exact', [unit('Đặc khu Trường Sa', 'Tỉnh Khánh Hòa', 'toàn bộ', 'Xã Song Tử Tây, Huyện Trường Sa, Tỉnh Khánh Hòa')]],
  'Phường Đa Kao, Quận 1, TP.HCM': ['ambiguous', ['Phường Tân Định', 'Phường Sài Gòn'].map(name =>
    unit(name, 'Thành phố Hồ Chí Minh', 'một phần', 'Phường Đa Kao, Quận 1, Thành phố Hồ Chí Minh')), 'Phường Đa Kao được chia cho 2 đơn vị.'],
  'Phường Sài Gòn, TP.HCM': ['already_new', [unit('Phường Sài Gòn', 'Thành phố Hồ Chí Minh')]]
}

/** What the address add-on answers to the addresses above. */
function convert (query) {
  const [status, candidates, note = ''] = known[query] ?? ['not_found', [], 'Không nhận ra đơn vị hành chính.']
  const { address = null, commune = null, province = null } = status === 'ambiguous' ? {} : candidates[0] ?? {}
  return { query, status, address, commune, province, street: '', candidates, note }
}

/** A file with commas, and without line breaks in its cells. */
function convertFile (text, columns) {
  if (!text) return { status: 400, json: { error: 'File trống.' } }
  const write = cells => cells.map(cell => /[",]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell).join(',') + '\r\n'
  const [header, ...rows] = text.trimEnd().split(/\r?\n/).map(line =>
    [...`,${line}`.matchAll(/,(?:"((?:[^"]|"")*)"|([^,]*))/g)].map(([, quoted, plain]) => quoted?.replaceAll('""', '"') ?? plain))
  const chosen = (columns.length ? columns : ['Địa chỉ']).map(name => header.indexOf(name))
  if (chosen.includes(-1)) return { status: 400, json: { error: `Không rõ cột địa chỉ, hãy chọn bằng column. Các cột trong file: ${header.join(', ')}.`, columns: header } }
  return { text: '\ufeff' + write([...header, 'trang_thai', 'dia_chi_moi', 'xa_moi', 'ma_xa', 'tinh_moi', 'ma_tinh', 'kha_nang', 'ghi_chu']) + rows.map(row => {
    const { status, address, commune, province, candidates, note } = convert(chosen.map(i => row[i]).join(', '))
    return write([...row, status, address ?? '', commune ?? '', '', province ?? '', '', address ? '' : candidates.map(c => c.address).join(' | '), note])
  }).join('') }
}

/** What each service answers: { json, status } or { file }. */
const answers = {
  search ({ pathname, searchParams }) {
    if (pathname === '/status') return { json: { status: 0, message: 'OK' } }
    if (pathname === '/reverse') return { json: { display_name: HOANG_SA } }
    if (searchParams.get('q').includes('Trường Sa')) return { json: [{ display_name: 'Đặc khu Trường Sa, Tỉnh Khánh Hòa, Việt Nam', lat: '8.645', lon: '111.92', boundingbox: ['6.5', '12', '111', '117.8'] }] }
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
  features: ({ pathname, searchParams }) => pathname === '/functions/population/items.json'
    ? { json: collection([feature(null, JSON.parse(searchParams.get('area')).coordinates[0][0][0][0] > 110
        ? { people: null, year: 2025, area_km2: 400, no_data: 1, note: `Không có dữ liệu dân số cho vùng này (${HOANG_SA}), không có nghĩa là không có người ở` }
        : { people: 123456, year: 2025, area_km2: 400, no_data: 0, note: null })]) }
    : { json: { collections: [], features: [feature(null, { commune: 'Đặc khu Hoàng Sa', province: 'Thành phố Đà Nẵng', country: 'Việt Nam' })] } },
  tiles: request => tileJson(request, request.pathname.split('/')[1]),
  terrain: request => tileJson(request, request.pathname.startsWith('/contours') && 'contour'),
  imagery,
  address ({ pathname, searchParams, body }) {
    if (pathname === '/health') return { json: { status: 'ok' } }
    return pathname === '/batch' ? convertFile(body, searchParams.getAll('column')) : { json: convert(searchParams.get('q')) }
  }
}

/**
 * Starts everything. `replace` can be filled at any time, for example
 * replace.search = request => ({ status: 500 }), or ({ delay: 1000 }) to be slow, or ({ hang: true }) to cut the connection,
 * or ({ text, cut: true }) to cut it after the text.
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
    // Browsers ask before they send some requests. The address add-on does not know the question.
    if (incoming.method === 'OPTIONS') return response.writeHead(501).end()
    request.headers = incoming.headers
    request.body = ''
    for await (const piece of incoming.setEncoding('utf8')) request.body += piece
    const normal = answers[name](request)
    const { delay = 0, status = 200, hang, cut, json, text, file, png } = { ...normal, ...replace[name]?.(request) }
    await new Promise(resolve => setTimeout(resolve, delay))
    if (hang) return response.destroy()
    let body = text ?? (json === undefined ? '' : JSON.stringify(json))
    let type = 'application/json'
    if (png) [body, type] = [png, 'image/png']
    if (file || text) type = TYPES[extname(file ?? request.pathname)] ?? 'application/octet-stream'
    if (file) body = await readFile(file).catch(() => null)
    response.writeHead(body === null ? 404 : status, { 'content-type': type, 'access-control-allow-origin': '*' })
    if (cut) return response.write(body, () => response.destroy())
    response.end(body)
  }).listen(ports[name]))
  await Promise.all(servers.map(server => new Promise((resolve, reject) => { server.once('listening', resolve); server.once('error', reject) })))
  return { url: `http://localhost:${ports.demo}`, replace, close: () => servers.forEach(server => { server.close(); server.closeAllConnections() }) }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!process.argv[2]) { console.error('Usage: fake_services.mjs <directory with maplibre-gl.js>'); process.exit(1) }
  console.log((await startServices(process.argv[2], { off: (process.env.OFF ?? '').split(',') })).url)
}
