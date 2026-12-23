// WGS 84 to VN-2000 and back. No dependency on the browser: tested by addons/tests/vn2000.test.mjs.
// Points are [longitude, latitude] in WGS 84 and { x: northing, y: easting } in VN-2000, as Vietnamese
// documents name them. For reference only: the parameters are good to about a metre.
//
// Sources:
// - Circular 973/2001/TT-TCDC: VN-2000 uses the WGS 84 ellipsoid, transverse Mercator, scale 0.9999 for
//   3-degree zones and 0.9996 for 6-degree zones, 500 km added to the easting.
// - Decision 05/2007/QD-BTNMT: the seven parameters. It gives neither direction nor formula. Both are in
//   the guidance 1123/DDBD-CNTD (2007), quoted by jmes.humg.edu.vn/images/paper/13._Vu_Dinh_Toan.pdf, and
//   they agree with EPSG:6960: VN-2000 to WGS 84, "coordinate frame" rotation. A TOWGS84 or +towgs84 is
//   a "position vector" and needs the three rotations with the opposite sign. epsg.io does not turn
//   them, and strings copied from there are 0.5 to 0.8 m off.

const rad = d => d * Math.PI / 180
const deg = r => r * 180 / Math.PI

// ---------- Datum ----------

const A = 6378137
const F = 1 / 298.257223563
const E2 = F * (2 - F)
const SHIFT = [-191.90441429, -39.30318279, -111.45032835]
const [RX, RY, RZ] = [-0.00928836, 0.01975479, -0.00427372].map(second => rad(second / 3600))
const SCALE = 1.000000252906278

/** Geocentric coordinates of a point on the ellipsoid. */
function toGeocentric ([lon, lat]) {
  const n = A / Math.sqrt(1 - E2 * Math.sin(lat) ** 2)
  return [n * Math.cos(lat) * Math.cos(lon), n * Math.cos(lat) * Math.sin(lon), n * (1 - E2) * Math.sin(lat)]
}

/** Bowring's formula, exact to far below a millimetre near the ground. The height is dropped. */
function toGeographic ([x, y, z]) {
  const p = Math.hypot(x, y)
  const t = Math.atan2(z, p * (1 - F))
  return [Math.atan2(y, x), Math.atan2(z + E2 / (1 - F) * A * Math.sin(t) ** 3, p - E2 * A * Math.cos(t) ** 3)]
}

const vnToWgs = ([x, y, z]) => [
  SHIFT[0] + SCALE * (x + RZ * y - RY * z),
  SHIFT[1] + SCALE * (-RZ * x + y + RX * z),
  SHIFT[2] + SCALE * (RY * x - RX * y + z)
]

/** Inverse of vnToWgs. Each round divides the error by ten million. */
function wgsToVn (wgs) {
  let vn = wgs
  for (let i = 0; i < 3; i++) {
    const back = vnToWgs(vn)
    vn = vn.map((v, axis) => v + wgs[axis] - back[axis])
  }
  return vn
}

// ---------- Projection ----------

// Krueger's series to the fourth order of the third flattening. Unlike the usual formulas it stays
// exact far from the central meridian: Hoang Sa and Truong Sa are up to 9 degrees from theirs.
const N = F / (2 - F)
const R = A / (1 + N) * (1 + N ** 2 / 4 + N ** 4 / 64)
const series = rows => rows.map(row => row.reduce((sum, c, i) => sum + c * N ** (i + 1), 0))
const ALPHA = series([[1 / 2, -2 / 3, 5 / 16, 41 / 180], [0, 13 / 48, -3 / 5, 557 / 1440], [0, 0, 61 / 240, -103 / 140], [0, 0, 0, 49561 / 161280]])
const BETA = series([[1 / 2, -2 / 3, 37 / 96, -1 / 360], [0, 1 / 48, 1 / 15, -437 / 1440], [0, 0, 17 / 480, -37 / 840], [0, 0, 0, 4397 / 161280]])
const DELTA = series([[2, -2 / 3, -2, 116 / 45], [0, 7 / 3, -8 / 5, -227 / 45], [0, 0, 56 / 15, -136 / 35], [0, 0, 0, 4279 / 630]])

const sum = (terms, f) => terms.reduce((total, term, i) => total + term * f(2 * (i + 1)), 0)
const scaleOf = zoneWidth => zoneWidth === 6 ? 0.9996 : 0.9999
const EASTING = 500000

function project ([lon, lat], meridian, zoneWidth) {
  const e = Math.sqrt(E2)
  const t = Math.sinh(Math.atanh(Math.sin(lat)) - e * Math.atanh(e * Math.sin(lat)))
  const l = lon - rad(meridian)
  const xi = Math.atan2(t, Math.cos(l))
  const eta = Math.atanh(Math.sin(l) / Math.sqrt(1 + t * t))
  const k = scaleOf(zoneWidth) * R
  return {
    x: k * (xi + sum(ALPHA, m => Math.sin(m * xi) * Math.cosh(m * eta))),
    y: EASTING + k * (eta + sum(ALPHA, m => Math.cos(m * xi) * Math.sinh(m * eta)))
  }
}

function unproject ({ x, y }, meridian, zoneWidth) {
  const k = scaleOf(zoneWidth) * R
  const [xi, eta] = [x / k, (y - EASTING) / k]
  const xi1 = xi - sum(BETA, m => Math.sin(m * xi) * Math.cosh(m * eta))
  const eta1 = eta - sum(BETA, m => Math.cos(m * xi) * Math.sinh(m * eta))
  const chi = Math.asin(Math.sin(xi1) / Math.cosh(eta1))
  return [rad(meridian) + Math.atan2(Math.sinh(eta1), Math.cos(xi1)), chi + sum(DELTA, m => Math.sin(m * chi))]
}

/** [lon, lat] in WGS 84 to { x, y } in metres. The meridian is in degrees, the zone 3 or 6 degrees wide. */
export const toVn2000 = (at, meridian, zoneWidth = 3) =>
  project(toGeographic(wgsToVn(toGeocentric(at.map(rad)))), meridian, zoneWidth)

/** { x: northing, y: easting } in metres to [lon, lat] in WGS 84. */
export const fromVn2000 = (point, meridian, zoneWidth = 3) =>
  toGeographic(vnToWgs(toGeocentric(unproject(point, meridian, zoneWidth)))).map(deg)

/** False when X and Y are swapped, or for the wrong kind of coordinates. NaN counts as outside. */
export const isInVietnam = ([lon, lat]) => lon >= 101 && lon <= 118.5 && lat >= 6 && lat <= 24

// ---------- Central meridians ----------

// Meridians of cadastral maps: the 34 provinces, each with the provinces it was formed from.
// - Before the merger: appendix 1 of Circular 26/2024/TT-BTNMT, the same values as Circular 973/2001.
//   datafiles.chinhphu.vn/cpp/files/vbpq/2025/01/26-btnmt.pdf
// - Since 1 July 2025: appendix 1 as replaced by Circular 23/2025/TT-BNNMT, article 8 clause 5. A province
//   keeps every meridian of its parts. The land office picks one for a new survey (same clause), and maps
//   made before the merger keep theirs (clause 4). So no single meridian per province can be given.
// Provincial administrative maps are another matter: Circular 24/2025/TT-BNNMT gives them one meridian
// per province, sometimes a different one (Lai Chau 104°45′).
export const PROVINCES = {
  'An Giang': { 'An Giang': 104.75, 'Kiên Giang': 104.5 },
  'Bắc Ninh': { 'Bắc Ninh': 105.5, 'Bắc Giang': 107 },
  'Cà Mau': { 'Cà Mau': 104.5, 'Bạc Liêu': 105 },
  'Cao Bằng': { 'Cao Bằng': 105.75 },
  'Cần Thơ': { 'Cần Thơ': 105, 'Hậu Giang': 105, 'Sóc Trăng': 105.5 },
  'Đà Nẵng': { 'Đà Nẵng': 107.75, 'Quảng Nam': 107.75 },
  'Đắk Lắk': { 'Đắk Lắk': 108.5, 'Phú Yên': 108.5 },
  'Điện Biên': { 'Điện Biên': 103 },
  'Đồng Nai': { 'Đồng Nai': 107.75, 'Bình Phước': 106.25 },
  'Đồng Tháp': { 'Đồng Tháp': 105, 'Tiền Giang': 105.75 },
  'Gia Lai': { 'Gia Lai': 108.5, 'Bình Định': 108.25 },
  'Hà Nội': { 'Hà Nội': 105 },
  'Hà Tĩnh': { 'Hà Tĩnh': 105.5 },
  'Hải Phòng': { 'Hải Phòng': 105.75, 'Hải Dương': 105.5 },
  'Hồ Chí Minh': { 'Hồ Chí Minh': 105.75, 'Bình Dương': 105.75, 'Bà Rịa - Vũng Tàu': 107.75 },
  Huế: { 'Thừa Thiên - Huế': 107 },
  'Hưng Yên': { 'Hưng Yên': 105.5, 'Thái Bình': 105.5 },
  'Khánh Hòa': { 'Khánh Hòa': 108.25, 'Ninh Thuận': 108.25 },
  'Lai Châu': { 'Lai Châu': 103 },
  'Lạng Sơn': { 'Lạng Sơn': 107.25 },
  'Lào Cai': { 'Lào Cai': 104.75, 'Yên Bái': 104.75 },
  'Lâm Đồng': { 'Lâm Đồng': 107.75, 'Bình Thuận': 108.5, 'Đắk Nông': 108.5 },
  'Nghệ An': { 'Nghệ An': 104.75 },
  'Ninh Bình': { 'Ninh Bình': 105, 'Hà Nam': 105, 'Nam Định': 105.5 },
  'Phú Thọ': { 'Phú Thọ': 104.75, 'Hòa Bình': 106, 'Vĩnh Phúc': 105 },
  'Quảng Ngãi': { 'Quảng Ngãi': 108, 'Kon Tum': 107.5 },
  'Quảng Ninh': { 'Quảng Ninh': 107.75 },
  'Quảng Trị': { 'Quảng Trị': 106.25, 'Quảng Bình': 106 },
  'Sơn La': { 'Sơn La': 104 },
  'Tây Ninh': { 'Tây Ninh': 105.5, 'Long An': 105.75 },
  'Thái Nguyên': { 'Thái Nguyên': 106.5, 'Bắc Kạn': 106.5 },
  'Thanh Hóa': { 'Thanh Hóa': 105 },
  'Tuyên Quang': { 'Tuyên Quang': 106, 'Hà Giang': 105.5 },
  'Vĩnh Long': { 'Vĩnh Long': 105.5, 'Bến Tre': 105.75, 'Trà Vinh': 105.5 }
}

/** Zones of topographic maps, tables 2 and 3 of Circular 973/2001: [meridian, width]. */
export const MAP_ZONES = [...[102, 105, 108, 111, 114, 117].map(m => [m, 3]), ...[105, 111, 117].map(m => [m, 6])]

/** Meridians in use in a current province, from west to east. */
export const centralMeridians = province =>
  [...new Set(Object.values(PROVINCES[province] ?? {}))].sort((a, b) => a - b)

// Without accents, because the tone mark is written in two ways: Hòa and Hoà.
const plain = text => text.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/gi, 'd').toLowerCase()
  .replace(/^(tinh|thanh pho|tp\.?) /, '').trim()
const byPlainName = new Map(Object.keys(PROVINCES).map(name => [plain(name), name]))

/** Current province named in an address such as "Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam". */
export function provinceOf (address) {
  // From the end: streets are named after provinces too.
  for (const part of address.split(',').reverse()) {
    const name = byPlainName.get(plain(part.trim()))
    if (name) return name
  }
  return null
}

// ---------- Text ----------

export function formatMeridian (meridian) {
  const minutes = Math.round(meridian * 60)
  return `${Math.floor(minutes / 60)}°${String(minutes % 60).padStart(2, '0')}′`
}

export const formatZone = ([meridian, width]) => formatMeridian(meridian) + (width === 6 ? ' múi 6°' : '')

/** One line per possible meridian: the chosen [meridian, width], or else those of the province. */
export function vn2000Lines (at, address, zone = null) {
  const zones = zone ? [zone] : centralMeridians(provinceOf(address)).map(m => [m, 3])
  return zones.map(([meridian, width]) => {
    const { x, y } = toVn2000(at, meridian, width)
    return `VN-2000, ${formatZone([meridian, width])}: X ${x.toFixed(2)}, Y ${y.toFixed(2)}`
  })
}

/** Metres typed with a decimal point or comma, with or without separators. Null if it is something else. */
export function parseMetres (text) {
  const compact = text.replace(/\s/g, '')
  // A single "548.188" is read as thousands: no VN-2000 coordinate in Vietnam is below 1000 m.
  const grouped = compact.match(/^(\d{1,3}(?:([.,])\d{3})(?:\2\d{3})*)(?:(?!\2)[.,](\d+))?$/)
  if (grouped) return Number(`${grouped[1].replace(/[.,]/g, '')}.${grouped[3] ?? 0}`)
  return /^\d+(?:[.,]\d+)?$/.test(compact) ? Number(compact.replace(',', '.')) : null
}
