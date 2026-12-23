// node --test addons/tests/geometry.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  area, bounds, decodePolyline, formatArea, formatDuration, formatLength, formatPeople, length, parseCoordinates, polygonParameter, toFeatures
} from '../demo/www/geometry.mjs'

const near = (actual, expected, share) => assert.ok(Math.abs(actual - expected) <= expected * share, `${actual} is not ${expected}`)

test('length of one degree of latitude', () => near(length([[108, 16], [108, 17]]), 111195, 0.001))
test('length of a single point is zero', () => assert.equal(length([[108, 16]]), 0))
test('area of one square degree at the equator', () => near(area([[0, 0], [1, 0], [1, 1], [0, 1]]), 1.2364e10, 0.002))
test('area does not depend on direction, nor on closing the ring', () => {
  const ring = [[108, 16], [109, 16], [109, 17], [108, 17]]
  near(area([...ring].reverse()), area(ring), 1e-9)
  near(area([...ring, ring[0]]), area(ring), 1e-9)
})
test('Valhalla shapes use six decimals', () =>
  assert.deepEqual(decodePolyline('_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI'), [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]]))
test('formats', () => {
  assert.equal(formatLength(950), '950 m')
  assert.equal(formatLength(12345), '12,35 km')
  assert.equal(formatArea(5000), '5.000 m²')
  assert.equal(formatArea(2.5e6), '2,5 km²')
  assert.equal(formatDuration(50), '1 phút')
  assert.equal(formatDuration(3700), '1 giờ 2 phút')
  assert.equal(formatDuration(7170), '2 giờ 0 phút')
})
test('people are rounded, called an estimate and dated', () => {
  assert.equal(formatPeople({ people: 123456, year: 2025, note: null }), 'Khoảng 120.000 người sinh sống ở đó (ước tính 2025)')
  assert.equal(formatPeople({ people: 996, year: 2025, note: null }), 'Khoảng 1.000 người sinh sống ở đó (ước tính 2025)')
  assert.equal(formatPeople({ people: 0, year: 2025, note: null }), 'Dưới 100 người sinh sống ở đó (ước tính 2025)')
  assert.equal(formatPeople({ people: 5000, year: 2025, note: 'Chưa gồm biển' }), 'Khoảng 5.000 người sinh sống ở đó (ước tính 2025). Chưa gồm biển')
})
test('no data is not zero people', () =>
  assert.equal(formatPeople({ people: null, year: 2025, note: 'Không có dữ liệu dân số cho vùng này' }), 'Không có dữ liệu dân số cho vùng này'))
test('an outline fits in a URL and keeps its area', () => {
  const circle = (x, y, r, points) => Array.from({ length: points + 1 }, (_, i) => [x + r * Math.cos(i / points * 2 * Math.PI), y + r * Math.sin(i / points * 2 * Math.PI)])
  const read = text => JSON.parse(decodeURIComponent(text))
  const text = polygonParameter({ type: 'Polygon', coordinates: [circle(108, 16, 0.2, 4000), circle(108, 16, 0.1, 2000)] })
  assert.ok(text.length <= 7000)
  const { type, coordinates: [[outer, hole], ...others] } = read(text)
  assert.equal(type, 'MultiPolygon')
  assert.equal(others.length, 0)
  for (const ring of [outer, hole]) assert.deepEqual(ring[0], ring.at(-1))
  near(area(outer), area(circle(108, 16, 0.2, 4000)), 0.01)
  near(area(hole), area(circle(108, 16, 0.1, 2000)), 0.02)
  // What gets too small disappears, and never leaves its hole behind.
  const small = read(polygonParameter({ type: 'MultiPolygon', coordinates: [[circle(108, 16, 0.2, 4000)], [circle(109, 16, 0.00004, 40), circle(109, 16, 0.00002, 40)]] }))
  assert.equal(small.coordinates.length, 1)
  const square = [[108, 16], [108.1, 16], [108.1, 16.1], [108, 16.1], [108, 16]]
  assert.deepEqual(read(polygonParameter({ type: 'Polygon', coordinates: [square] })).coordinates, [[square]])
})
test('coordinates typed in the search box: latitude first, like map sites', () => {
  assert.deepEqual(parseCoordinates('16.534, 111.608'), [111.608, 16.534])
  assert.deepEqual(parseCoordinates(' 8.645 111.92 '), [111.92, 8.645])
  assert.deepEqual(parseCoordinates('111.608, 16.534'), [111.608, 16.534])
  assert.equal(parseCoordinates('12 Hoàng Sa'), null)
  assert.equal(parseCoordinates('200, 300'), null)
})
test('imported GeoJSON', () => {
  const geometry = { type: 'Point', coordinates: [108, 16] }
  assert.equal(toFeatures(geometry).length, 1)
  assert.equal(toFeatures({ type: 'Feature', properties: null, geometry })[0].properties.constructor, Object)
  assert.equal(toFeatures({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry }, { type: 'Feature', geometry: null }] }).length, 1)
  assert.throws(() => toFeatures({ hello: 1 }))
  assert.throws(() => toFeatures(null))
})
test('imported GeoJSON that cannot be drawn', () => {
  const feature = (type, coordinates) => ({ type: 'Feature', geometry: { type, coordinates } })
  assert.deepEqual(toFeatures(feature('Point', [])), []) // RFC 7946: the same as no geometry
  assert.throws(() => toFeatures(feature('Point', [549000, 1780000]))) // metres, VN-2000 for example
  assert.throws(() => toFeatures(feature('Point', ['108', '16'])))
  assert.throws(() => toFeatures(feature('LineString', [108, 16])))
  assert.throws(() => toFeatures(feature('Polygon', [[]])))
  assert.throws(() => toFeatures(feature('Circle', [108, 16])))
  assert.throws(() => toFeatures({ type: 'GeometryCollection' }))
  assert.equal(toFeatures({ type: 'GeometryCollection', geometries: [feature('Point', [108, 16]).geometry] }).length, 1)
})
test('bounds of any geometry', () => {
  const f = geometry => ({ type: 'Feature', properties: {}, geometry })
  assert.deepEqual(bounds([
    f({ type: 'Point', coordinates: [112, 9] }),
    f({ type: 'GeometryCollection', geometries: [{ type: 'Polygon', coordinates: [[[108, 16], [109, 16], [109, 17], [108, 16]]] }] })
  ]), [[108, 9], [112, 17]])
  assert.equal(bounds([]), null)
})
