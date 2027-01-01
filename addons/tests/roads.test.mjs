import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { alerts, group, parseGeoJSON } from '../roads/www/model.mjs'

const data = JSON.parse(readFileSync(new URL('../roads/www/sample.geojson', import.meta.url)))
test('Road review groups and orders the events in the offline sample', () => {
  const features = parseGeoJSON(data)
  assert.deepEqual(alerts([...features].reverse()).map(f => f.properties.index), [1, 4, 5, 11])
  assert.equal(features.filter(f => group(f) === 'signs').length, 4)
  assert.equal(features.filter(f => group(f) === 'issues').length, 1)
  assert.deepEqual(features, data.features)
})
test('Reject malformed locations and keep missing geometry for QA', () => {
  assert.throws(() => parseGeoJSON({ type: 'Feature', geometry: { type: 'Point', coordinates: [108, 99] } }))
  assert.equal(parseGeoJSON({ type: 'Feature', geometry: null }).length, 1)
})

import { routeMonitor } from '../roads/www/live.mjs'
test('GPS replay uses confirmed events on the same route only and rejects sample points', () => {
  const features = structuredClone(data.features)
  assert.throws(() => routeMonitor(features))
  const route = features.find(f => f.properties.kind === 'matched')
  delete route.properties.sample
  assert.throws(() => routeMonitor(features))
  const camera = alerts(features)[0]
  delete camera.properties.sample
  camera.properties.review = true
  assert.throws(() => routeMonitor(features))
  camera.properties.review = false
  const monitor = routeMonitor(features)
  const [longitude, latitude] = camera.geometry.coordinates
  assert.ok(monitor({ longitude, latitude, accuracy: 43 }).error)
  assert.ok(monitor({ longitude, latitude: latitude + 0.1, accuracy: 10 }).error)
  assert.equal(monitor({ longitude, latitude, accuracy: 4 }).event, undefined)
  assert.equal(monitor({ longitude, latitude, accuracy: 4, heading: 90 }).event, camera)
  assert.equal(monitor({ longitude: longitude + 0.001, latitude, accuracy: 4 }).remaining, 85)
  assert.equal(monitor({ longitude: longitude + 0.002, latitude, accuracy: 4 }).event, undefined)
})

test('A reopened sign blocks a previously verified alert even on a fresh import', () => {
  const rows = structuredClone(data.features).filter(f => ['matched', 'camera'].includes(f.properties.kind))
  for (const f of rows) delete f.properties.sample
  alerts(rows)[0].properties.source_id = 'node/1'
  const sign = { id: 'node/1', geometry: data.features[0].geometry, properties: { review: 'open', reviewed: true } }
  assert.throws(() => routeMonitor([...rows, sign]), /xác minh/)
  sign.properties.review = 'confirmed'
  assert.doesNotThrow(() => routeMonitor([...rows, sign]))
})
