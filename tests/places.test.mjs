// web/files/vn-places.js on a small made-up index:  node --test tests/places.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseCoordinates, VnPlaces } from '../web/files/vn-places.js'

const hash = key => [...key].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 65521, 0) % 4
const files = {
  'search/index.json': {
    types: ['Đường'], houses: 4,
    admin: [['Phường Sài Gòn', 'Thành phố Hồ Chí Minh'], ['Phường Hải Châu', 'Thành phố Đà Nẵng']],
    words: Object.fromEntries(['nguyen', 'hue', 'ho', 'chi', 'minh'].map(w => [w, [0, 40]]))
  },
  'search/0.json': Object.fromEntries(['nguyen', 'hue', 'ho', 'chi', 'minh'].map(w => [w, [['Đường Nguyễn Huệ', 0, 106.7, 10.77, 0, 40]]])),
  'nearby/index.json': { step: 0.25, types: ['Cây xăng'], kinds: [{ id: 'fuel', label: 'Cây xăng', cells: ['426_43', '427_43', '440_60'] }] },
  'nearby/fuel/426_43.json': [['', 0, 106.70, 10.77, 0], ['Petrolimex', 0, 106.74, 10.77, 0]],
  'nearby/fuel/427_43.json': [['PVOIL', 0, 106.751, 10.77, 0]],
  'nearby/fuel/440_60.json': [['Far', 0, 110.1, 15.1, 1]]
}
for (let i = 0; i < 4; i++) files[`house/${i}.json`] = {}
files[`house/${hash('nguyen hue')}.json`]['nguyen hue'] = [
  ['Nguyễn Huệ', 0, [['12', 106.701, 10.77], ['14A', 106.702, 10.77], ['12/5', 106.703, 10.77]]],
  ['Đường Nguyễn Huệ', 1, [['12', 108.2, 16.06]]]]
files[`house/${hash('3 2')}.json`]['3 2'] = [['Đường 3/2', 0, [['268', 106.67, 10.76]]]]
const places = data => new VnPlaces('', async url => { if (!data[url.slice(1)]) throw new Error(url); return data[url.slice(1)] })
const names = async (text, options) => (await places(files).search(text, options)).map(p => `${p.name}, ${p.commune}`)

test('house numbers', async () => {
  assert.deepEqual((await names('12 nguyễn huệ')).slice(0, 2), ['12 Nguyễn Huệ, Phường Sài Gòn', '12 Đường Nguyễn Huệ, Phường Hải Châu'])
  assert.equal((await names('12 nguyen hue', { near: [108.2, 16] }))[0], '12 Đường Nguyễn Huệ, Phường Hải Châu')
  assert.deepEqual(await names('số 12 đường Nguyễn Huệ, Đà Nẵng'), ['12 Đường Nguyễn Huệ, Phường Hải Châu'])
  assert.equal((await names('12 nguyen hue quan 1 tphcm'))[0], '12 Nguyễn Huệ, Phường Sài Gòn')
  assert.equal((await names('12/5 nguyen hue'))[0], '12/5 Nguyễn Huệ, Phường Sài Gòn')
  assert.equal((await names('14a Nguyen Hue'))[0], '14A Nguyễn Huệ, Phường Sài Gòn')
  assert.equal((await names('268 đường 3/2'))[0], '268 Đường 3/2, Phường Sài Gòn')
})

test('a number that is not there: the street, then the closest numbers', async () => {
  assert.deepEqual((await names('16 nguyen hue ho chi minh')).slice(0, 2), ['Đường Nguyễn Huệ, Phường Sài Gòn', '14A Nguyễn Huệ, Phường Sài Gòn'])
  assert.deepEqual(await names('500 nguyen hue'), ['Đường Nguyễn Huệ, Phường Sài Gòn'])
})

test('without a number nothing changes, nor on a map without house numbers', async () => {
  assert.deepEqual(await names('nguyen hue'), ['Đường Nguyễn Huệ, Phường Sài Gòn'])
  const old = { ...files, 'search/index.json': { ...files['search/index.json'], houses: undefined } }
  assert.deepEqual(await places(old).search('12 nguyen hue'), [])
})

test('nearby', async () => {
  const found = await places(files).nearby('fuel', [106.749, 10.77])
  assert.deepEqual(found.map(p => p.name), ['PVOIL', 'Petrolimex', 'Cây xăng'])
  assert.ok(Math.abs(found[0].distance - 219) < 5, String(found[0].distance))
  assert.equal((await places(files).nearby('fuel', [106.749, 10.77], { limit: 1 }))[0].name, 'PVOIL')
  assert.deepEqual(await places(files).nearby('fuel', [104, 20]), [])
  await assert.rejects(places(files).nearby('nothing', [104, 20]))
})

test('coordinates', () => {
  for (const text of ['21.0285, 105.8542', '105.8542 21.0285', '(21.0285,105.8542)', '21.0285;105.8542', '21,0285 105,8542', '21.0285N 105.8542E', '21.0285° 105.8542°']) {
    assert.deepEqual(parseCoordinates(text), [105.8542, 21.0285], text)
  }
  const [lon, lat] = parseCoordinates('21°01\'42.6"N 105°51\'15.1"E')
  assert.ok(Math.abs(lat - 21.0285) < 1e-4 && Math.abs(lon - 105.8542) < 1e-4)
  for (const text of ['12 nguyen hue', '48.85, 2.35', '21.0285', '12 14', '', 'quốc lộ 1']) assert.equal(parseCoordinates(text), null, text)
})
