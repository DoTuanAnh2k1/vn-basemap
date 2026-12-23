// node --test addons/tests/vn2000.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  centralMeridians, formatMeridian, fromVn2000, isInVietnam, parseMetres, PROVINCES, provinceOf, toVn2000, vn2000Lines
} from '../demo/www/vn2000.mjs'

// Computed by Esri's geometry service (Projection Engine, not PROJ) on 2026-12-23, transformation 6960:
// https://sampleserver6.arcgisonline.com/arcgis/rest/services/Utilities/Geometry/GeometryServer/project
//   ?inSR=4326&outSR=9217&transformation=6960&transformForward=false&geometries=111.92,8.645&f=json
// Turning the rotations the wrong way moves these points by 0.5 to 0.8 m, so the tolerance below notices.
const REFERENCE = [ // name, EPSG code, longitude, latitude, meridian, zone width, X (north), Y (east)
  ['Hà Nội', 5897, 105.8525, 21.0288, 105, 3, 2326377.58164, 588415.05438],
  ['Hà Nội', 3405, 105.8525, 21.0288, 105, 6, 2325679.59857, 588388.52721],
  ['Lạng Sơn', 9215, 106.76, 21.85, 107.25, 3, 2417140.52443, 449158.03304],
  ['Lai Châu', 9205, 103.46, 22.39, 103, 3, 2476915.80391, 547168.77924],
  ['Cà Mau', 9207, 104.72, 8.61, 104.5, 3, 952139.46719, 524017.87339],
  ['TP. Hồ Chí Minh', 9210, 106.7009, 10.7769, 105.75, 3, 1191942.30496, 603797.26074],
  ['Nha Trang', 9217, 109.19, 12.24, 108.25, 3, 1353790.23480, 602076.18191],
  ['Đà Nẵng', 5899, 108.2022, 16.0544, 107.75, 3, 1775651.16057, 548188.29873],
  ['Phú Lâm', 5899, 112.339, 16.834, 107.75, 3, 1867548.55246, 989285.32493],
  ['Phú Lâm', 3406, 112.339, 16.834, 111, 6, 1861790.18220, 642469.73173],
  ['Trường Sa Lớn', 9217, 111.92, 8.645, 108.25, 3, 957952.93549, 903962.40855],
  ['Trường Sa Lớn', 3406, 111.92, 8.645, 111, 6, 955841.83744, 601028.54470]
]
const near = (actual, expected, tolerance) =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} is not ${expected}`)

for (const [name, code, lon, lat, meridian, width, x, y] of REFERENCE) {
  test(`${name}, EPSG:${code}`, () => {
    const plane = toVn2000([lon, lat], meridian, width)
    near(plane.x, x, 0.001)
    near(plane.y, y, 0.001)
    // 2e-8 degree is 2 mm. The height is dropped both ways, which costs a millimetre on the way back.
    const back = fromVn2000({ x, y }, meridian, width)
    near(back[0], lon, 2e-8)
    near(back[1], lat, 2e-8)
  })
}

// Appendix 1 of Circular 23/2025/TT-BNNMT, article 8 clause 5: the 34 provinces, copied on its own
// from the document. PROVINCES comes from the 63 provinces of Circular 26/2024/TT-BTNMT.
const CURRENT = {
  'Lai Châu': [103], 'Điện Biên': [103], 'Sơn La': [104], 'An Giang': [104.5, 104.75], 'Cà Mau': [104.5, 105],
  'Lào Cai': [104.75], 'Nghệ An': [104.75], 'Phú Thọ': [104.75, 105, 106], 'Thanh Hóa': [105],
  'Đồng Tháp': [105, 105.75], 'Cần Thơ': [105, 105.5], 'Hà Nội': [105], 'Ninh Bình': [105, 105.5],
  'Tuyên Quang': [105.5, 106], 'Hải Phòng': [105.5, 105.75], 'Hà Tĩnh': [105.5], 'Bắc Ninh': [105.5, 107],
  'Hưng Yên': [105.5], 'Tây Ninh': [105.5, 105.75], 'Vĩnh Long': [105.5, 105.75], 'Cao Bằng': [105.75],
  'Hồ Chí Minh': [105.75, 107.75], 'Đồng Nai': [106.25, 107.75], 'Quảng Trị': [106, 106.25],
  'Thái Nguyên': [106.5], Huế: [107], 'Lạng Sơn': [107.25], 'Quảng Ngãi': [107.5, 108], 'Quảng Ninh': [107.75],
  'Đà Nẵng': [107.75], 'Lâm Đồng': [107.75, 108.5], 'Khánh Hòa': [108.25], 'Gia Lai': [108.25, 108.5],
  'Đắk Lắk': [108.5]
}
test('meridians of the 34 provinces, from two documents', () => {
  assert.equal(Object.keys(PROVINCES).length, 34)
  assert.equal(Object.values(PROVINCES).flatMap(Object.keys).length, 63)
  for (const [name, meridians] of Object.entries(CURRENT)) assert.deepEqual(centralMeridians(name), meridians, name)
})
test('province in an address', () => {
  assert.equal(provinceOf('Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam'), 'Đà Nẵng')
  assert.equal(provinceOf('Đặc khu Trường Sa, Tỉnh Khánh Hoà, Việt Nam'), 'Khánh Hòa')
  assert.equal(provinceOf('Đường Hà Nội, Phường Thuận Hóa, Thành phố Huế, 49000, Việt Nam'), 'Huế')
  assert.equal(provinceOf(''), null)
})
test('lines shown for a clicked point', () => {
  const phuLam = [112.339, 16.834]
  assert.deepEqual(vn2000Lines(phuLam, 'Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam'),
    ['VN-2000, 107°45′: X 1867548.55, Y 989285.32'])
  assert.equal(vn2000Lines([108, 11.5], 'Tỉnh Lâm Đồng, Việt Nam').length, 2)
  assert.deepEqual(vn2000Lines(phuLam, ''), [])
  assert.deepEqual(vn2000Lines(phuLam, '', [111, 6]), ['VN-2000, 111°00′ múi 6°: X 1861790.18, Y 642469.73'])
})
test('metres as written in documents', () => {
  for (const text of ['1775651.16', '1775651,16', '1 775 651,16', '1.775.651,16', '1,775,651.16']) assert.equal(parseMetres(text), 1775651.16, text)
  assert.equal(parseMetres('548188.299'), 548188.299)
  assert.equal(parseMetres('548.188'), 548188)
  assert.equal(parseMetres('1.775.651'), 1775651)
  for (const text of ['', 'abc', '12m', '1,2,3']) assert.equal(parseMetres(text), null, text)
})
test('meridians in degrees and minutes', () => {
  assert.equal(formatMeridian(107.75), '107°45′')
  assert.equal(formatMeridian(105), '105°00′')
})
test('swapped or mistyped input is noticed', () => {
  assert.ok(isInVietnam(fromVn2000({ x: 1775651.16, y: 548188.3 }, 107.75)))
  assert.ok(isInVietnam(fromVn2000({ x: 957952.94, y: 903962.41 }, 108.25)))
  assert.ok(!isInVietnam(fromVn2000({ x: 548188.3, y: 1775651.16 }, 107.75)))
  assert.ok(!isInVietnam(fromVn2000({ x: 1775651.16, y: 48548188.3 }, 107.75)))
})
