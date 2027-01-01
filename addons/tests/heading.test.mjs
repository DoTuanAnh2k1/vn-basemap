import test from 'node:test'
import assert from 'node:assert/strict'
import { routeMonitor } from '../roads/www/live.mjs'

function monitor (line = [[108, 16], [108.003, 16]]) {
  return routeMonitor([
    { geometry: { type: 'LineString', coordinates: line }, properties: { kind: 'matched' } },
    { geometry: { type: 'Point', coordinates: line[0] },
      properties: { index: 0, review: 'confirmed', distance_m: 200, message: 'Test' } }
  ])
}
const fix = (x, heading = null, speed = null) => ({ longitude: 108 + x / 100000, latitude: 16, accuracy: 4, heading, speed })

test('A reverse GPS course suppresses events until forward travel resumes', () => {
  const evaluate = monitor()
  assert.match(evaluate(fix(70, 270, 10)).error, /ngược/)
  assert.equal(evaluate(fix(69, 90, 0)).event, undefined)
  assert.ok(evaluate(fix(70, 90)).event)
  assert.equal(evaluate(fix(71, 0, 12)).event, undefined)
})

test('Heading wraps around north and accepts either course at a turn', () => {
  const evaluate = monitor([[108, 16], [108.001, 16], [108.001, 16.001]])
  assert.ok(evaluate(fix(100, 90, 5)).event)
  assert.ok(evaluate(fix(100, 359, 5)).event)
  assert.equal(evaluate({ ...fix(100, 180, 5), latitude: 16.0002 }).event, undefined)
})

test('Without heading, infer direction from cumulative movement beyond positional uncertainty', () => {
  const evaluate = monitor()
  assert.equal(evaluate(fix(90)).event, undefined)
  assert.equal(evaluate(fix(86, NaN)).event, undefined)
  assert.equal(evaluate(fix(83)).event, undefined)
  assert.match(evaluate(fix(79)).error, /ngược/)
  assert.equal(evaluate(fix(80, 90, 0.2)).event, undefined)
  assert.ok(evaluate(fix(91)).event)
})

test('Distant return legs remain ambiguous even with a course', () => {
  const evaluate = monitor([[108, 16], [108.003, 16], [108, 16]])
  assert.match(evaluate(fix(20, 90, 5)).error, /Vị trí/)
})

test('Reacquire travel direction after leaving the route', () => {
  const evaluate = monitor()
  assert.ok(evaluate(fix(40, 90, 10)).event)
  assert.match(evaluate({ ...fix(41), latitude: 17 }).error, /Ngoài tuyến/)
  assert.equal(evaluate(fix(45)).event, undefined)
  assert.ok(evaluate(fix(60)).event)
})
