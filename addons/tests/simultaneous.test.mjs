import test from 'node:test'
import assert from 'node:assert/strict'
import { routeMonitor } from '../roads/www/live.mjs'

const start = [108, 16]
const route = {
  type: 'Feature', properties: { kind: 'matched' },
  geometry: { type: 'LineString', coordinates: [start, [108.004, 16]] }
}
function warning (message, distance, review = false) {
  return {
    type: 'Feature', geometry: { type: 'Point', coordinates: start },
    properties: { message, index: 0, distance_m: distance, review }
  }
}

test('Show all reviewed warnings at the closest active location, keeping the first event for older callers', () => {
  const camera = warning('Speed camera', 150)
  const closure = warning('Access prohibited', 150, 'confirmed')
  const further = warning('Turn restriction', 210)
  const monitor = routeMonitor([route, further, camera, warning('Needs review', 150, true), closure])
  const at = longitude => monitor({ longitude, latitude: 16, accuracy: 3, heading: 90, speed: 10 })
  assert.deepEqual(at(108), { event: camera, events: [camera, closure], remaining: 150 })
  assert.deepEqual(at(108.0015).events, [further])
  assert.deepEqual(at(108.003), {})
})

test('Rounding to decimetres at different vertices keeps co-located events together', () => {
  const point = [108.001, 16]
  const path = { ...route, geometry: { type: 'LineString', coordinates: [start, point, [108.004, 16]] } }
  const a = warning('First', 150)
  const b = warning('Second', 43.1)
  b.geometry.coordinates = point
  b.properties.index = 1
  const result = routeMonitor([path, a, b])({ longitude: 108.0011, latitude: 16, accuracy: 3, heading: 90 })
  assert.equal(result.events.length, 2)
})
