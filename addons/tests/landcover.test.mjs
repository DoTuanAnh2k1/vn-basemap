// node --test addons/tests/landcover.test.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { classAt, CLASSES, sharesIn, spans } from '../demo/www/landcover.mjs'

const [trees, , , crops] = CLASSES
const source = { tiles: ['http://localhost/{z}/{x}/{y}'], maxzoom: 14 }
const near = (actual, expected, by) => assert.ok(Math.abs(actual - expected) <= by, `${actual} is not ${expected}`)
const square = (x, y, size) => [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]

/** Tiles where classOf(lon, lat of the pixel) is the class. Counts the tiles read. */
function world (classOf) {
  const read = async url => {
    read.count++
    const [z, x, y] = url.split('/').slice(-3).map(Number)
    const pixels = new Uint8ClampedArray(256 * 256 * 4)
    for (let i = 0; i < 256 * 256; i++) {
      const lon = (x + (i % 256 + 0.5) / 256) / 2 ** z * 360 - 180
      const lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + (Math.floor(i / 256) + 0.5) / 256) / 2 ** z))) * 180 / Math.PI
      const found = classOf(lon, lat)
      if (found) pixels.set([...[1, 3, 5].map(at => parseInt(found.colour.slice(at, at + 2), 16)), 255], i * 4)
    }
    return pixels
  }
  read.count = 0
  return read
}

test('same codes and colours as the tiles', () => {
  const table = readFileSync(new URL('../imagery/build_tiles.py', import.meta.url), 'utf8').match(/^CLASSES = \{([^}]*)\}/m)[1]
  const made = [...table.matchAll(/(\d+): \((\d+), (\d+), (\d+)\)/g)].map(([, code, ...rgb]) =>
    `${code} #${rgb.map(v => Number(v).toString(16).padStart(2, '0')).join('')}`)
  assert.deepEqual(CLASSES.map(c => `${c.code} ${c.colour}`), made)
})
test('class at a point', async () => {
  const read = world(lon => lon < 108.2 ? trees : lon < 108.3 ? crops : undefined)
  assert.equal(await classAt(source, [108.1999, 16], read), trees)
  assert.equal(await classAt(source, [108.2001, 16], read), crops)
  assert.equal(await classAt(source, [108.3001, 16], read), undefined)
  assert.equal(await classAt(source, [112.921, 7.892], async () => null), undefined)
})
test('rows of a shape with a hole', () => {
  assert.deepEqual(spans([square(0, 0, 10), square(4, 4, 2)], 5), [[0, 4], [6, 10]])
  assert.deepEqual(spans([square(0, 0, 10), square(4, 4, 2)], 8), [[0, 10]])
  assert.deepEqual(spans([square(0, 0, 10)], 11), [])
})
test('shares in an area', async () => {
  const { zoom, known, shares } = await sharesIn(source, { type: 'Polygon', coordinates: [square(108.2, 16, 0.04)] }, world(lon => lon < 108.21 ? trees : crops))
  assert.equal(zoom, 14)
  near(known, 1, 1e-9)
  near(shares.get(trees), 0.25, 0.005)
  near(shares.get(crops), 0.75, 0.005)
})
test('holes and other parts', async () => {
  const read = world(lon => lon < 108.21 ? trees : crops)
  const hole = await sharesIn(source, { type: 'Polygon', coordinates: [square(108.2, 16, 0.04), square(108.2, 16, 0.01)] }, read)
  near(hole.shares.get(trees), 3 / 15, 0.005)
  const parts = await sharesIn(source, { type: 'MultiPolygon', coordinates: [[square(108.2, 16, 0.01)], [square(108.22, 16, 0.01)]] }, read)
  near(parts.shares.get(trees), 0.5, 0.005)
})
test('missing data is told apart', async () => {
  const half = await sharesIn(source, { type: 'Polygon', coordinates: [square(108.2, 16, 0.04)] }, world(lon => lon < 108.22 ? trees : undefined))
  near(half.known, 0.5, 0.005)
  assert.equal(half.shares.get(trees), 1)
  const none = await sharesIn(source, { type: 'Polygon', coordinates: [square(112.9, 7.88, 0.04)] }, async () => null)
  assert.deepEqual([none.known, none.shares.size], [0, 0])
})
test('a large area takes a bounded number of tiles, and counts the ground, not the pixels', async () => {
  const read = world((lon, lat) => lat < 15 ? trees : crops)
  const { zoom, shares } = await sharesIn(source, { type: 'Polygon', coordinates: [[[104, 7], [112, 7], [112, 23], [104, 23]]] }, read)
  assert.ok(read.count <= 64 && zoom < 14, `${read.count} tiles of zoom ${zoom}`)
  const ground = (a, b) => Math.sin(b * Math.PI / 180) - Math.sin(a * Math.PI / 180)
  near(shares.get(trees), ground(7, 15) / ground(7, 23), 0.005)
})
