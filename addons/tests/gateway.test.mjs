// What configure.sh writes from .env, and which tokens auth.mjs accepts. Without nginx: check_gateway.mjs runs the gateway.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'

const SCRIPT = fileURLToPath(new URL('../gateway/configure.sh', import.meta.url))
const NAMES = ['search', 'routing', 'features', 'tiles', 'terrain', 'imagery', 'wms', 'address', 'api', 'demo']
const TOKEN = 'gis-team-2f6c1b9e07d4'
const OTHER = 'partner-8a1d5c3e90b7'
const directories = []
after(() => directories.forEach(path => rmSync(path, { recursive: true })))

function directory (files = {}) {
  const path = mkdtempSync(join(tmpdir(), 'gateway-'))
  directories.push(path)
  for (const [name, text] of Object.entries(files)) writeFileSync(join(path, name), text)
  return path
}

/** { status, output, files } */
function configure (env = {}, certificates = {}) {
  const out = directory()
  const { status, stdout, stderr } = spawnSync('sh', [SCRIPT, out], { encoding: 'utf8', env: { PATH: process.env.PATH, CERTS: directory(certificates), ...env } })
  return { status, output: stdout + stderr, files: Object.fromEntries(readdirSync(out).map(name => [name, readFileSync(join(out, name), 'utf8')])) }
}

const access = files => Object.fromEntries(NAMES.map(name => {
  const text = files[`access-${name}.conf`]
  return [name, text.includes('return 403') ? 'closed' : text.includes('$allowed') ? 'token' : 'open']
}))

/** The services that the demo page is told about. */
function demo (files, origin) {
  const window = {}
  new Function('window', 'location', files['demo-config.js'])(window, { origin })
  return window.SERVICES
}

test('everything but the map is closed by default', () => {
  const { status, files } = configure()
  assert.equal(status, 0)
  assert.deepEqual([...new Set(Object.values(access(files)))], ['closed'])
  assert.match(files['listen.conf'], /listen 80 default_server;/)
  assert.match(files['http.conf'], /\$site_scheme \{ default http; \}/)
  assert.match(files['http.conf'], /\$site_host \{ default \$http_host; \}/)
  assert.doesNotMatch(files['http.conf'], /acme|max-age/)
})

test('services are opened by name, to everyone or with a token', () => {
  const { files, output } = configure({ OPEN: 'search, routing demo', PROTECTED: 'wms,terrain', TOKENS: `${TOKEN} ${OTHER}` })
  assert.deepEqual(access(files), { search: 'open', routing: 'open', features: 'closed', tiles: 'closed', terrain: 'token', imagery: 'closed', wms: 'token', address: 'closed', api: 'closed', demo: 'open' })
  for (const text of [output, ...Object.values(files)]) assert.ok(!text.includes(TOKEN) && !text.includes(OTHER), 'no token in the configuration or the log')
})

test('a mistake stops the gateway instead of opening something else', () => {
  for (const [env, message] of [
    [{ OPEN: 'gis' }, /gis.*features/],
    [{ OPEN: 'postgis' }, /postgis/],
    [{ OPEN: 'mcp' }, /mcp/],
    [{ OPEN: '*' }, /\*/],
    [{ PROTECTED: 'wms' }, /TOKENS/],
    [{ PROTECTED: 'wms', TOKENS: 'short' }, /20/],
    [{ PROTECTED: 'wms', TOKENS: `${TOKEN}";}` }, /TOKENS/],
    [{ OPEN: 'wms', PROTECTED: 'wms', TOKENS: TOKEN }, /wms/],
    [{ DOMAIN: 'https://map.example.vn' }, /DOMAIN/],
    [{ DOMAIN: 'map.example.vn; }' }, /DOMAIN/],
    [{ DOMAIN: 'map.example.vn', EMAIL: 'a b@c' }, /EMAIL/],
    [{ DOMAIN: 'map.example.vn', ACME_URL: 'http://x' }, /ACME_URL/],
    [{ SEARCH_PORT: '127.0.0.1:8081' }, /SEARCH_PORT/],
    [{ ADDRESS_MAX_MB: '10m' }, /ADDRESS_MAX_MB/]
  ]) {
    const { status, output } = configure(env)
    assert.equal(status, 1, JSON.stringify(env))
    assert.match(output, message)
    assert.ok(!output.includes(TOKEN))
  }
  assert.match(configure({ DOMAIN: 'map.example.vn' }, { 'cert.pem': '' }).output, /key\.pem/)
})

test('a domain gets a certificate from ACME, or the one in certs/', () => {
  const { files } = configure({ DOMAIN: 'Map.Example.vn', EMAIL: 'admin@example.vn' })
  assert.match(files['http.conf'], /\$site_host \{ default map\.example\.vn; \}/)
  assert.match(files['http.conf'], /uri https:\/\/acme-v02\.api\.letsencrypt\.org\/directory;/)
  assert.match(files['http.conf'], /contact admin@example\.vn;/)
  assert.match(files['listen.conf'], /server_name map\.example\.vn;[^]*ssl_certificate \$acme_certificate;/)
  assert.match(files['redirect.conf'], /return 301 https:\/\/map\.example\.vn\$request_uri;[^]*ssl_reject_handshake on;/)

  const own = configure({ DOMAIN: 'map.example.vn', HTTPS_PORT: '8443' }, { 'cert.pem': '', 'key.pem': '' }).files
  assert.match(own['listen.conf'], /ssl_certificate \S+\/cert\.pem;/)
  assert.doesNotMatch(own['http.conf'] + own['listen.conf'], /acme/)
  assert.match(own['http.conf'], /\$site_host \{ default map\.example\.vn:8443; \}/)
  assert.match(own['redirect.conf'], /https:\/\/map\.example\.vn:8443\$request_uri/)

  // The certificates of a test server must not be taken for real ones.
  const state = env => configure({ DOMAIN: 'map.example.vn', ...env }).files['http.conf'].match(/state_path (\S+);/)[1]
  assert.notEqual(state({}), state({ ACME_URL: 'https://acme-staging-v02.api.letsencrypt.org/directory' }))
})

test('the demo page only hears of services that its visitors can use', () => {
  const origin = 'https://map.example.vn'
  assert.deepEqual(demo(configure({ OPEN: 'demo search', PROTECTED: 'tiles', TOKENS: TOKEN }).files, origin), { map: origin, search: `${origin}/search` })
  assert.deepEqual(demo(configure({ OPEN: 'search', PROTECTED: 'demo tiles', TOKENS: TOKEN }).files, origin), { map: origin, search: `${origin}/search`, tiles: `${origin}/tiles` })
})

test('errors of the gateway in front of the API are those of openapi.json', () => {
  const read = path => readFileSync(new URL(path, import.meta.url), 'utf8')
  const codes = JSON.parse(read('../api/openapi.json'))['x-problem-codes']
  const found = [...read('../gateway/nginx.conf').matchAll(/^ +(\d+|default) '("title".*)';$/gm)]
  assert.equal(found.length, 5)
  for (const [, status, text] of found) assert.equal(codes[JSON.parse(`{${text}}`).code].status, status === 'default' ? 503 : Number(status))
})

test('tokens', async () => {
  const { default: auth } = await import('../gateway/auth.mjs')
  const digests = configure({ PROTECTED: 'wms', TOKENS: `${TOKEN},${OTHER}` }).files['http.conf'].match(/\$token_digests \{ default "(.*)"; \}/)[1]
  const allowed = (header, list = digests) => auth.allowed({ headersIn: header === undefined ? {} : { Authorization: header }, variables: { token_digests: list } })
  const basic = text => `Basic ${Buffer.from(text).toString('base64')}`
  for (const header of [`Bearer ${TOKEN}`, `bearer ${OTHER}`, basic(`gis:${TOKEN}`), basic(`:${OTHER}`)]) assert.equal(allowed(header), '1', header)
  for (const header of [undefined, '', 'Bearer', 'Bearer ', TOKEN, `Bearer ${TOKEN}x`, `Bearer ${TOKEN.slice(0, -1)}`, `Bearer ${TOKEN.toUpperCase()}`, `Bearer ${TOKEN} ${OTHER}`,
    `Bearer ${digests}`, basic(''), basic(TOKEN), basic(`${TOKEN}:`), basic(`${TOKEN}:x`), 'Basic %%%', `Digest ${TOKEN}`]) {
    assert.equal(allowed(header), '0', header)
  }
  assert.equal(allowed('Bearer ', ''), '0')
  assert.equal(allowed(undefined, ''), '0')
})
