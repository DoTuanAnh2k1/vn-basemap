// node --test addons/tests/geometry.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  area, bounds, decodePolyline, formatArea, formatDuration, formatLength, length, parseCoordinates, toFeatures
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
test('bounds of any geometry', () => {
  const f = geometry => ({ type: 'Feature', properties: {}, geometry })
  assert.deepEqual(bounds([
    f({ type: 'Point', coordinates: [112, 9] }),
    f({ type: 'GeometryCollection', geometries: [{ type: 'Polygon', coordinates: [[[108, 16], [109, 16], [109, 17], [108, 16]]] }] })
  ]), [[108, 9], [112, 17]])
  assert.equal(bounds([]), null)
})
