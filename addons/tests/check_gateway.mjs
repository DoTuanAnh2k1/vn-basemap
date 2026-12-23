#!/usr/bin/env node
// Starts the gateway and checks what a visitor gets. Needs Docker and openssl, no package. Exits with 1 on failure.
//
//   node addons/tests/check_gateway.mjs                     in front of stand-ins: who gets in, limits, cache, addresses
//   node addons/tests/check_gateway.mjs acme                a certificate from a test authority (Pebble)
//   node addons/tests/check_gateway.mjs real map,search     in front of these services, already running on this computer:
//                                                           map, search, routing, gis, terrain, imagery, wms, address, api
//
// Uses a Compose project and ports of its own, and reads no .env.
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import http from 'node:http'
import https from 'node:https'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { check, finish, sleep } from './chrome.mjs'
import { startServices } from './fake_services.mjs'

const [mode = 'stand-ins', names = ''] = process.argv.slice(2)
const COMPOSE = fileURLToPath(new URL('../gateway/compose.yml', import.meta.url))
const HTTP_PORT = 18080
const HTTPS_PORT = 18443
const DOMAIN = 'map.example.test'
const TOKEN = 'check-first-2f6c1b9e07d4'
const OTHER = 'check-Second-8a1d5c3e90b7'
const ADD_ONS = ['search', 'routing', 'features', 'tiles', 'terrain', 'imagery', 'wms', 'address', 'api', 'demo']
const directory = mkdtempSync(join(tmpdir(), 'gateway-'))
const override = join(directory, 'compose.json')
const bearer = token => ({ authorization: `Bearer ${token}` })
const basic = text => ({ authorization: `Basic ${Buffer.from(text).toString('base64')}` })

// ---------- The gateway ----------

function compose (args, env = {}) {
  const { status, stdout, stderr } = spawnSync('docker', ['compose', '--env-file', '/dev/null', '-p', 'vn-basemap-gateway-test', '-f', COMPOSE, '-f', override, ...args],
    { encoding: 'utf8', env: { ...process.env, HTTP_PORT, HTTPS_PORT, ...env } })
  return { ok: status === 0, output: stdout + stderr }
}

/** `services`: more of the Compose file, see `acme`. */
function start (title, env, services = {}) {
  console.log(`\n# ${title}`)
  mkdirSync(join(directory, 'certs'), { recursive: true })
  writeFileSync(override, JSON.stringify({ services: { gateway: { volumes: [`${directory}/certs:/certs:ro`] }, ...services } }))
  const { ok, output } = compose(['up', '-d', '--wait', '--wait-timeout', '90'], env)
  check(ok, 'the gateway starts')
  if (!ok) throw new Error(`${output}\n${compose(['logs', '--tail', '50']).output}`)
}

/** Sends the path as it is, and sees headers that come twice. `secure`: to DOMAIN over https. */
function ask (path, { method = 'GET', headers = {}, body, secure = false, name = DOMAIN, host, ca } = {}) {
  const started = Date.now()
  return new Promise((resolve, reject) => {
    const options = { host: '127.0.0.1', path, method, agent: false, timeout: 60000, headers: { ...headers } }
    if (host ?? secure) options.headers.host = host ?? `${name}:${HTTPS_PORT}`
    if (body) options.headers['content-length'] = Buffer.byteLength(body)
    const request = secure
      ? https.request({ ...options, port: HTTPS_PORT, servername: name, ca, rejectUnauthorized: Boolean(ca) })
      : http.request({ ...options, port: HTTP_PORT })
    let answered = false
    request.on('response', async response => {
      answered = true
      const parts = []
      try { for await (const part of response) parts.push(part) } catch {}
      const text = Buffer.concat(parts).toString()
      resolve({
        status: response.statusCode,
        headers: response.headers,
        text,
        ms: Date.now() - started,
        count: header => response.rawHeaders.filter((key, i) => i % 2 === 0 && key.toLowerCase() === header).length,
        get error () { try { return JSON.parse(text).error ?? JSON.parse(text).detail } catch { return undefined } }
      })
    })
    // A body that is too large may still be on its way when the answer comes.
    request.on('error', error => { if (!answered) setTimeout(() => answered || reject(error), 500) })
    request.on('timeout', () => request.destroy(new Error('no answer within a minute')))
    request.end(body)
  })
}
const short = ({ status, text }) => `HTTP ${status} ${text.slice(0, 90).replaceAll('\n', ' ')}`

/** Addresses in an answer that lead to this server, by its public name or by one that only works inside. */
const ownAddresses = text => (text.match(/https?:\/\/[^\s"'<>\\]+/g) ?? []).filter(address => /^https?:\/\/(map\.example\.test|localhost|127\.|172\.|host\.docker|(map|search|routing|features|tiles|terrain|wms|address)[:/])/.test(address))

/** The answer to `path` only has addresses below `base`, and the first that matches `follow` works. */
async function checkAddresses (path, base, follow, options = {}) {
  const answer = await ask(path, options)
  const found = ownAddresses(answer.text)
  const wrong = found.filter(address => !`${address}/`.startsWith(`${base}/`) && !address.startsWith(`${base}?`))
  check(answer.status === 200 && found.length && !wrong.length, `addresses in ${path}: ${wrong[0] ? `wrong: ${wrong[0]}` : found[0] ?? short(answer)}`)
  if (!follow) return
  const next = found.find(address => follow.test(address))
  if (!next) return check(false, `${path} has an address like ${follow}`)
  // A tile with part of Vietnam.
  const values = { z: 6, x: 51, y: 29, TileMatrix: 6, TileCol: 51, TileRow: 29, TileMatrixSet: 'webmercator' }
  const url = new URL(next.replaceAll('&amp;', '&').replace(/\{(\w+)\}/g, (_, key) => values[key]))
  const reached = await ask(url.pathname + url.search, options)
  check([200, 204].includes(reached.status), `which leads to ${url.pathname}: HTTP ${reached.status}`)
}

function makeCertificate () {
  mkdirSync(join(directory, 'certs'), { recursive: true })
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', `/CN=${DOMAIN}`, '-addext', `subjectAltName=DNS:${DOMAIN}`,
    '-keyout', join(directory, 'certs/key.pem'), '-out', join(directory, 'certs/cert.pem')], { stdio: 'ignore' })
  return execFileSync('openssl', ['x509', '-in', join(directory, 'certs/cert.pem')])
}

// ---------- Stand-ins ----------

/**
 * Like fake_services.mjs, with the addresses that the real services put in their answers. Each line follows the source:
 * tileserver-gl v5.6.0 src/utils.js and server.js, pg_featureserv 20250917 internal/service/util.go (serveURLBase),
 * Nominatim 5.3.3 server/falcon/server.py (falcon's forwarded_prefix), MapProxy 8.1.1 request/base.py. Martin is there.
 */
async function startStandIns () {
  const services = await startServices('.', { offset: 20000 })
  const asked = [] // every request that got past the gateway
  const seen = (service, answer) => request => {
    asked.push({ service, path: request.pathname, headers: request.headers, length: request.body.length })
    return answer?.(request)
  }
  const proto = h => h['x-forwarded-proto'] || 'http'
  const host = h => h['x-forwarded-host'] || h.host
  Object.assign(services.replace, {
    map: seen('map', ({ pathname, headers: h }) => {
      const port = h['x-forwarded-port'] ?? h.host.split(':')[1]
      const base = `${h['x-forwarded-protocol'] || proto(h)}://${host(h).split(':')[0]}${port ? `:${port}` : ''}${h['x-forwarded-path'] ?? ''}`
      if (pathname === '/styles/vn/style.json') return { file: undefined, json: { version: 8, glyphs: `${base}/fonts/{fontstack}/{range}.pbf`, sources: { vn: { url: `${base}/data/vn.json` } } } }
      if (pathname === '/data/vn.json') return { file: undefined, json: { tiles: [`${base}/data/vn/{z}/{x}/{y}.pbf`] } }
      if (pathname === '/styles/vn/wmts.xml') return { file: undefined, json: undefined, text: `<ResourceURL xmlns="http://www.opengis.net/wmts/1.0" template="${base}/styles/vn/256/{TileMatrix}/{TileCol}/{TileRow}.png"/>` }
      if (/^\/(mcp|postgis|gis|nothing)/.test(pathname)) return { file: undefined, status: 404 }
      return { file: undefined, json: undefined, text: `picture ${pathname}` }
    }),
    features: seen('features', ({ pathname, headers: h }) => {
      if (/html/.test(h.accept ?? '') || pathname.endsWith('.html')) return { json: undefined, text: '<script>new ol.source.OSM()</script>' }
      const base = `${h.forwarded ? 'http://forged' : `${proto(h)}://${host(h)}`}/`
      return { json: { links: [{ href: `${base}collections.html` }, { href: `${base}collections/vn.communes` }] } }
    }),
    search: seen('search', ({ searchParams, headers: h }) => searchParams.get('format') === 'xml'
      ? { json: undefined, text: `<searchresults more_url="${proto(h)}://${host(h)}/search?q=x&amp;format=xml"/>` }
      : {}),
    routing: seen('routing'),
    tiles: seen('tiles'),
    terrain: seen('terrain'),
    address: seen('address')
  })
  const wms = http.createServer((request, response) => {
    const h = request.headers
    asked.push({ service: 'wms', path: request.url, headers: h, length: 0 })
    response.writeHead(200, { 'content-type': 'text/xml', 'access-control-allow-origin': '*' })
    response.end(`<OnlineResource xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="${proto(h)}://${host(h)}${h['x-script-name'] ?? '/mapproxy'}/service?"/>`)
  }).listen(28087)
  const api = http.createServer((request, response) => {
    asked.push({ service: 'api', path: request.url, headers: request.headers, length: 0 })
    response.writeHead(request.method === 'DELETE' ? 405 : 200, { 'content-type': 'application/json', 'access-control-allow-origin': '*', 'retry-after': '5' })
    response.end('{"items": [], "more": false}')
  }).listen(28092)
  const closeAll = (...servers) => servers.forEach(server => { server.close(); server.closeAllConnections() })
  return { asked, closeWms: () => closeAll(wms, api), close: () => { services.close(); closeAll(wms, api) } }
}
const STAND_IN_PORTS = { MAP_PORT: 28080, SEARCH_PORT: 28081, ROUTING_PORT: 28082, GIS_FEATURES_PORT: 28083, GIS_TILES_PORT: 28084, TERRAIN_PORT: 28085, ADDRESS_PORT: 28086, WMS_PORT: 28087, API_PORT: 28092 }

async function checkStandIns () {
  const { asked, close, closeWms } = await startStandIns()
  const reached = async (path, options) => { // which services one request got to
    asked.length = 0
    const answer = await ask(path, options)
    return { ...answer, count: answer.count, error: answer.error, services: asked.map(r => r.service), requests: [...asked] }
  }
  try {
    start('Nothing set: only the map is open', STAND_IN_PORTS)
    const local = `http://localhost:${HTTP_PORT}`
    const options = { host: `localhost:${HTTP_PORT}` }
    check((await ask('/styles/vn/style.json')).status === 200, 'the map answers')
    for (const name of ADD_ONS) {
      const { status, error, services } = await reached(`/${name}/status`, { headers: bearer(TOKEN) })
      check(status === 403 && error?.includes(name) && !services.length, `${name} is closed: ${error}`)
    }
    for (const path of ['//search/status', '/%73earch/status', '/files/../search/status', '/search%2Fstatus', '/./search/./status', '/search/status?x=/styles/', '/address/batch', '/demo/config.js']) {
      const { status, services } = await reached(path)
      check(status === 403 && !services.length, `also as ${path}: HTTP ${status}`)
    }
    for (const path of ['/mcp', '/postgis/', '/gis/']) {
      const { status, services } = await reached(path)
      check(status === 404 && services.every(name => name === 'map'), `no ${path}: HTTP ${status}`)
    }

    start('Open and protected services', { ...STAND_IN_PORTS, OPEN: 'search, routing, features, address demo', PROTECTED: 'tiles terrain,wms api', TOKENS: `${TOKEN} ${OTHER}`, ADDRESS_MAX_MB: 4 })
    const token = { ...options, headers: bearer(TOKEN) }
    await checkAddresses('/styles/vn/style.json', local, /vn\.json/, options)
    await checkAddresses('/styles/vn/wmts.xml', local, /TileMatrix/, options)
    await checkAddresses('/features/collections.json', `${local}/features`, /communes/, options)
    await checkAddresses('/search/search?q=x&format=xml', `${local}/search/search`, /q=x/, options)
    await checkAddresses('/tiles/provinces', `${local}/tiles/provinces`, /\{z\}/, token)
    await checkAddresses('/terrain/elevation', `${local}/terrain/elevation`, /\{z\}/, token)
    await checkAddresses('/wms/service?REQUEST=GetCapabilities', `${local}/wms/service`, /service/, token)

    console.log('\n# Tokens')
    for (const [what, headers, wanted] of [
      ['no token', {}, 401], ['a wrong one', bearer('check-wrong-000000000000'), 401], ['in capitals', bearer(TOKEN.toUpperCase()), 401],
      ['as a user name', basic(`${TOKEN}:`), 401], ['a token', bearer(TOKEN), 200], ['the other one', bearer(OTHER), 200], ['as a password', basic(`gis:${OTHER}`), 200]
    ]) {
      const { status, headers: got, services, requests, error } = await reached('/wms/service', { headers })
      check(status === wanted && services.length === (wanted === 200 ? 1 : 0), `${what}: HTTP ${status} ${error ?? ''}`)
      if (wanted === 401) check(got['www-authenticate']?.startsWith('Basic realm='), 'and browsers ask for it')
      else check(!requests[0].headers.authorization, 'which the service does not get')
    }
    check((await ask(`/wms/service?token=${TOKEN}`)).status === 401, 'not in the address, where logs would keep it')

    console.log('\n# The API')
    const problem = async (what, wanted, code, path, more) => {
      const { status, headers, text, count } = await ask(path, more)
      let found = {}
      try { found = JSON.parse(text) } catch {}
      check(status === wanted && found.status === wanted && found.code === code && headers['content-type'] === 'application/problem+json' && count('access-control-allow-origin') === 1, `${what}: HTTP ${status} ${text.slice(0, 200)}`)
    }
    await problem('no token', 401, 'unauthorized', '/api/v1/places')
    const list = await reached('/api/v1/places?q=x', token)
    check(list.status === 200 && list.requests[0].path === '/v1/places?q=x' && list.count('retry-after') === 1, `with one: HTTP ${list.status} ${list.requests[0]?.path}`)
    check((await reached('/api/v1/matrix', { ...token, method: 'POST', body: '{}' })).services.length === 1, 'POST gets through')
    check((await reached('/api/v1/places', { ...token, method: 'DELETE' })).status === 405, 'the API itself refuses other methods')
    await problem('2 MB', 413, 'too_large', '/api/v1/matrix', { ...token, method: 'POST', body: 'x'.repeat(2 << 20) })
    check((await ask('/api')).headers.location === '/api/', '/api leads to the page')

    console.log('\n# Headers')
    for (const [what, path, wanted, more] of [
      ['the map', '/styles/vn/0/0/0.png', 200], ['an add-on', '/search/status', 200], ['without a token', '/wms/service', 401], ['a page of pg_featureserv', '/features/index.html', 404],
      ['a question before a request', '/wms/service', 204, { method: 'OPTIONS', headers: { 'access-control-request-method': 'GET', 'access-control-request-headers': 'authorization' } }],
      ['another method', '/search/status', 405, { method: 'DELETE' }], ['POST to the map', '/styles/vn/0/0/0.png', 405, { method: 'POST', body: 'x' }]
    ]) {
      const { status, headers, count, services } = await reached(path, { ...more, headers: { origin: 'https://other.example', ...more?.headers } })
      check(status === wanted && count('access-control-allow-origin') === 1 && headers['access-control-allow-origin'] === '*' && headers['x-content-type-options'] === 'nosniff',
        `${what}: HTTP ${status}, ${count('access-control-allow-origin')} Access-Control-Allow-Origin`)
      if (wanted >= 204) check(!services.length, 'and the service is not asked')
      if (wanted === 204) check(/authorization/i.test(headers['access-control-allow-headers']), 'tokens may be sent')
    }
    const page = await reached('/features/collections', { headers: { accept: 'text/html' } })
    check(page.text.includes('links'), 'browsers get JSON from pg_featureserv, not its page with a foreign base map')
    const forged = { forwarded: 'host=evil.example;proto=http', 'x-forwarded-host': 'evil.example', 'x-forwarded-proto': 'ftp', 'x-forwarded-protocol': 'ftp', 'x-forwarded-port': '1', 'x-forwarded-path': '/evil', 'x-forwarded-prefix': '/evil', 'x-rewrite-url': '/evil', 'x-script-name': '/evil' }
    // With a question mark, or the answer would come from the cache.
    for (const path of ['/styles/vn/style.json?forged', '/features/collections.json', '/search/search?q=x&format=xml', '/tiles/communes', '/terrain/contours', '/wms/service']) {
      const { text } = await ask(path, { ...options, headers: { ...forged, ...bearer(TOKEN) } })
      const found = ownAddresses(text)
      check(found.length && found.every(address => address.startsWith(`${local}/`)) && !/evil|forged|ftp:/.test(text), `${path} ignores forged headers`)
    }

    console.log('\n# Cache')
    const tile = '/styles/vn/6/51/29.png'
    const times = async (path, more) => (await reached(path, more)).services.length
    check(await times(tile) === 1 && await times(tile) === 0 && (await ask(tile)).text === `picture ${tile}`, 'a tile is drawn once')
    check(await times('/terrain/elevation/7/101/59', token) === 1 && await times('/terrain/elevation/7/101/59', token) === 0, 'elevation too')
    check((await ask('/terrain/elevation/7/101/59')).status === 401, 'and is not given away without a token')
    check(await times(`${tile}?1`) === 1 && await times(`${tile}?1`) === 1, 'made-up addresses do not fill the disk')
    check(await times('/search/status') === 1 && await times('/search/status') === 1, 'answers about places and people are not kept')
    check(compose(['exec', '-T', 'gateway', 'find', '/var/cache/gateway', '-type', 'f', '-delete']).ok && await times(tile) === 1 && await times(tile) === 0, 'cleared by the command in the README')

    console.log('\n# Demo page')
    const demo = await ask('/demo/config.js')
    check(demo.headers['content-type'] === 'text/javascript' && demo.text.includes('/search') && !/tiles|terrain/.test(demo.text), 'config.js has the open services, not the protected ones')
    for (const [path, type] of [['/demo/', 'text/html'], ['/demo/app.mjs', 'text/javascript'], ['/demo/style.css', 'text/css']]) {
      const { status, headers } = await ask(path)
      check(status === 200 && headers['content-type'] === type && headers['cache-control'] === 'no-cache', `${path}: HTTP ${status}, ${headers['content-type']}`)
    }
    const redirect = await ask('/demo')
    check(redirect.status === 301 && redirect.headers.location === '/demo/', `/demo leads to ${redirect.headers.location}`)

    console.log('\n# Limits')
    const large = 'x'.repeat(2 << 20)
    const tooLarge = await reached('/routing/route', { method: 'POST', body: large })
    check(tooLarge.status === 413 && tooLarge.count('access-control-allow-origin') === 1 && !tooLarge.services.length, `2 MB for routing: ${short(tooLarge)}`)
    const file = await reached('/address/batch', { method: 'POST', body: `Địa chỉ\n${large}` })
    check(file.status === 200 && file.requests[0]?.length > large.length, `2 MB of CSV: HTTP ${file.status}`)
    const tooLargeFile = await reached('/address/batch', { method: 'POST', body: large + large + large })
    check(tooLargeFile.status === 413 && !tooLargeFile.services.length, `6 MB, over the limit: HTTP ${tooLargeFile.status}`)
    const many = async (count, path, more) => {
      const statuses = (await Promise.all(Array.from({ length: count }, () => ask(path, more)))).map(answer => answer.status)
      return [200, 429].map(status => statuses.filter(s => s === status).length)
    }
    for (const [path, count, more] of [['/routing/status', 60], ['/search/status', 60], ['/wms/service', 400, token], ['/address/batch', 12, { method: 'POST', body: 'Địa chỉ\n' }], ['/styles/vn/static/108,16,5/2000x2000.png', 60]]) {
      const [ok, refused] = await many(count, path, more)
      check(ok > 0 && refused > 0 && ok + refused === count, `${count} at once to ${path}: ${ok} answered, ${refused} refused`)
    }
    const refused = (await Promise.all(Array.from({ length: 30 }, () => ask('/search/status')))).find(answer => answer.status === 429)
    check(refused?.error && refused.headers['retry-after'] && refused.count('access-control-allow-origin') === 1, `says so: ${refused?.error}`)
    const [tiles] = await many(200, '/styles/vn/7/101/59.png')
    check(tiles === 200, `the map itself is not limited: ${tiles} of 200 tiles`)

    console.log('\n# A service that stopped')
    closeWms()
    await sleep(3000)
    const gone = await ask('/wms/service', token)
    check(gone.status === 502 && gone.error?.includes('wms') && gone.ms < 6000 && gone.count('access-control-allow-origin') === 1, `${short(gone)}, after ${gone.ms} ms`)
    await problem('the API stopped too', 503, 'addon_unavailable', '/api/v1/places', token)
    check((await ask('/styles/vn/style.json')).status === 200, 'the others go on')
    const { ok, output } = compose(['logs'])
    check(ok && output.includes('/wms/service') && ![TOKEN, OTHER, 'q=x', 'evil'].some(text => output.toLowerCase().includes(text.toLowerCase())), 'the log has neither tokens nor what people looked for')

    const ca = makeCertificate()
    start('A domain, with a certificate of one\'s own', { ...STAND_IN_PORTS, DOMAIN, OPEN: 'search routing features tiles terrain wms address' })
    const site = `https://${DOMAIN}:${HTTPS_PORT}`
    const secure = { secure: true, ca }
    await checkAddresses('/styles/vn/style.json', site, /vn\.json/, secure)
    await checkAddresses('/styles/vn/wmts.xml', site, /TileMatrix/, secure)
    await checkAddresses('/features/collections.json', `${site}/features`, /communes/, secure)
    await checkAddresses('/search/search?q=x&format=xml', `${site}/search/search`, /q=x/, secure)
    await checkAddresses('/tiles/provinces', `${site}/tiles/provinces`, /\{z\}/, secure)
    await checkAddresses('/terrain/elevation', `${site}/terrain/elevation`, /\{z\}/, secure)
    for (const path of ['/styles/vn/style.json?port', '/tiles/provinces']) {
      check(ownAddresses((await ask(path, { ...secure, host: DOMAIN })).text)[0]?.startsWith(`${site}/`), `${path} does not depend on what the visitor calls the site`)
    }
    const plain = await ask('/styles/vn/?x=1', { host: DOMAIN })
    check(plain.status === 301 && plain.headers.location === `${site}/styles/vn/?x=1`, `http leads to ${plain.headers.location}`)
    check((await ask('/', secure)).headers['strict-transport-security']?.startsWith('max-age='), 'browsers stay on https')
    check(await ask('/', { secure: true, name: 'other.example' }).then(() => false, () => true), 'no certificate for another name')
    const other = await reached('/styles/vn/style.json', { ...secure, host: 'other.example' })
    check(other.status === 421 && !other.services.length, `another name over the same connection: HTTP ${other.status}`)
  } finally {
    close()
  }
}

// ---------- A certificate, from Pebble ----------

async function checkAcme () {
  // Pebble looks up DOMAIN in the network of the project, and asks for the proof on port 80 like Let's Encrypt.
  writeFileSync(join(directory, 'pebble.json'), JSON.stringify({ pebble: {
    listenAddress: '0.0.0.0:14000', managementListenAddress: '0.0.0.0:15000', certificate: 'test/certs/localhost/cert.pem', privateKey: 'test/certs/localhost/key.pem',
    httpPort: 80, tlsPort: 443, ocspResponderURL: '', externalAccountBindingRequired: false, retryAfter: { authz: 3, order: 5 }, keyAlgorithm: 'ecdsa',
    profiles: { default: { description: 'default', validityPeriod: 7776000 } }
  } }))
  const pebble = { image: 'ghcr.io/letsencrypt/pebble:2.10.3', command: ['-config', '/pebble.json'], environment: { PEBBLE_VA_NOSLEEP: '1', PEBBLE_WFE_NONCEREJECT: '0' }, volumes: [`${directory}/pebble.json:/pebble.json:ro`] }
  const gateway = { volumes: [`${directory}/certs:/certs:ro`], networks: { default: { aliases: [DOMAIN] } }, depends_on: ['pebble'] }
  mkdirSync(join(directory, 'certs'), { recursive: true })
  writeFileSync(override, JSON.stringify({ services: { gateway, pebble } }))
  // Its own certificate is not from a public authority either, as with one inside a company.
  if (!compose(['up', '-d', 'pebble']).ok || !compose(['cp', 'pebble:/test/certs/pebble.minica.pem', join(directory, 'certs/acme-ca.pem')]).ok) throw new Error(compose(['logs']).output)
  start('A certificate from an authority', { DOMAIN, EMAIL: 'admin@example.com', ACME_URL: 'https://pebble:14000/dir' }, { gateway, pebble })
  const issuer = () => new Promise(resolve => {
    const request = https.request({ host: '127.0.0.1', port: HTTPS_PORT, servername: DOMAIN, headers: { host: DOMAIN }, agent: false, rejectUnauthorized: false }, response => {
      resolve(response.socket.getPeerCertificate().issuer?.CN)
      response.resume()
    })
    request.on('error', () => resolve(undefined))
    request.end()
  })
  let found
  for (let i = 0; i < 60 && !(found = await issuer()); i++) await sleep(1000)
  check(found?.startsWith('Pebble'), `certificate from ${found}`)
  if (!found) console.log(compose(['logs', '--tail', '80']).output)
  compose(['restart', 'gateway'])
  for (let i = 0; i < 10 && !(found = await issuer()); i++) await sleep(1000)
  check(found?.startsWith('Pebble') && !/error/i.test(compose(['logs', '--since', '10s', 'gateway']).output), 'and it is still there after a restart')
}

// ---------- The real services ----------

async function checkReal () {
  makeCertificate()
  const running = names.split(',').flatMap(name => name === 'gis' ? ['features', 'tiles'] : name)
  start('The real services, over https', { DOMAIN, PROTECTED: ADD_ONS.join(' '), TOKENS: TOKEN })
  const site = `https://${DOMAIN}:${HTTPS_PORT}`
  const options = { secure: true, headers: { ...bearer(TOKEN), origin: 'https://other.example' } }
  const paths = {
    map: [['/styles/vn/style.json', '', /\/data\//], ['/styles/vn.json', '/styles/vn', /\{z\}/], ['/styles/vn/wmts.xml', '/styles/vn', /256\/\{TileMatrix\}/]],
    search: [[`/search/search?format=xml&q=${encodeURIComponent('Hoàng Sa')}`, '/search/search', /q=/]],
    features: [['/features/collections.json', '/features', /vn\.communes$/], ['/features/', '/features', /collections$/]],
    tiles: [['/tiles/provinces', '/tiles/provinces', /\{z\}/]],
    terrain: [['/terrain/elevation', '/terrain/elevation', /\{z\}/]],
    imagery: [['/imagery/landcover', '/imagery/landcover', /\{z\}/]],
    wms: [['/wms/wmts/1.0.0/WMTSCapabilities.xml', '/wms/wmts', /vn\/\{TileMatrixSet\}/], ['/wms/service?SERVICE=WMS&REQUEST=GetCapabilities', '/wms/service']]
  }
  const simple = {
    map: '/', search: '/search/status', features: '/features/collections/vn.provinces/items.json?limit=1', tiles: '/tiles/catalog', terrain: '/terrain/catalog', imagery: '/imagery/catalog', wms: '/wms/service?SERVICE=WMS&REQUEST=GetCapabilities', address: '/address/health', api: '/api/v1/provinces?limit=1',
    routing: `/routing/isochrone?json=${encodeURIComponent(JSON.stringify({ locations: [{ lat: 16.0544, lon: 108.2022 }], costing: 'pedestrian', contours: [{ time: 5 }] }))}`
  }
  for (const name of running) {
    const answer = await ask(simple[name], options)
    check(answer.status === 200 && answer.count('access-control-allow-origin') === 1, `${name}: HTTP ${answer.status}, ${answer.count('access-control-allow-origin')} Access-Control-Allow-Origin`)
    if (name !== 'map') check((await ask(simple[name], { secure: true })).status === 401, 'not without a token')
    for (const [path, base, follow] of paths[name] ?? []) {
      await checkAddresses(path, `${site}${base}`, follow, options)
    }
  }
  if (running.includes('features')) {
    const { headers } = await ask('/features/collections/', options)
    check(!headers.location || headers.location.startsWith('/features/'), `redirect of pg_featureserv: ${headers.location}`)
  }
  for (const [name, path] of [['map', '/styles/vn/6/51/29.png'], ['terrain', '/terrain/elevation/6/51/29'], ['imagery', '/imagery/landcover/6/50/28']]) {
    if (!running.includes(name)) continue
    const pictures = [await ask(path, options), await ask(path, options)]
    check(pictures.every(p => p.status === 200 && p.headers['content-type'] === 'image/png') && pictures[0].text === pictures[1].text, `${path} from the cache`)
  }
  check(!compose(['logs']).output.includes(TOKEN), 'no token in the log')
}

try {
  await { 'stand-ins': checkStandIns, acme: checkAcme, real: checkReal }[mode]()
} catch (error) {
  check(false, error.stack)
} finally {
  compose(['down', '-v'])
}
finish()
