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
