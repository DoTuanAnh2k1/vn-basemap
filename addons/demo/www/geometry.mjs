// Calculations of the demo page. No dependency on the browser: tested by addons/tests/geometry.test.mjs.
const RADIUS = 6371008.8
const rad = d => d * Math.PI / 180

/** Length in metres of a list of [lon, lat]. */
export function length (coords) {
  let sum = 0
  for (let i = 1; i < coords.length; i++) {
    const [lon1, lat1] = coords[i - 1].map(rad)
    const [lon2, lat2] = coords[i].map(rad)
    const h = Math.sin((lat2 - lat1) / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin((lon2 - lon1) / 2) ** 2
    sum += 2 * RADIUS * Math.asin(Math.sqrt(h))
  }
  return sum
}

/** Area in square metres of a ring of [lon, lat], closed or not. */
export function area (ring) {
  let sum = 0
  for (let i = 0; i < ring.length; i++) {
    const [lon1, lat1] = ring[i].map(rad)
    const [lon2, lat2] = ring[(i + 1) % ring.length].map(rad)
    sum += (lon2 - lon1) * (2 + Math.sin(lat1) + Math.sin(lat2))
  }
  return Math.abs(sum * RADIUS * RADIUS / 2)
}

/** Encoded polyline to [lon, lat]. Valhalla uses six decimals. */
export function decodePolyline (text, decimals = 6) {
  const coords = []
  const previous = [0, 0]
  let i = 0
  while (i < text.length) {
    for (const axis of [0, 1]) {
      let value = 0
      let shift = 0
      let byte
      do {
        byte = text.charCodeAt(i++) - 63
        value |= (byte & 31) << shift
        shift += 5
      } while (byte >= 32)
      previous[axis] += value & 1 ? ~(value >> 1) : value >> 1
    }
    coords.push([previous[1] / 10 ** decimals, previous[0] / 10 ** decimals])
  }
  return coords
}

const number = (value, digits) => value.toLocaleString('vi-VN', { maximumFractionDigits: digits })

export const formatLength = m => m < 1000 ? `${number(m, 0)} m` : `${number(m / 1000, 2)} km`

export const formatArea = m2 => m2 < 1e6 ? `${number(m2, 0)} m²` : `${number(m2 / 1e6, 2)} km²`

export function formatDuration (seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60))
  return minutes < 60 ? `${minutes} phút` : `${Math.floor(minutes / 60)} giờ ${minutes % 60} phút`
}

/** What the population function of the gis add-on answered, in words. */
export function formatPeople ({ people, year, note }) {
  if (people === null) return note
  const size = 10 ** Math.floor(Math.log10(people) - 1) // two digits, the estimate is not good for more
  const text = people < 100 ? 'Dưới 100' : `Khoảng ${number(Math.round(people / size) * size, 0)}`
  return `${text} người sinh sống ở đó (ước tính ${year})${note ? `. ${note}` : ''}`
}

/** Points of a closed ring, without those less than `tolerance` degrees off the line between the others. */
function thin (ring, tolerance) {
  const keep = new Set([0, ring.length - 1])
  const open = [[0, ring.length - 1]]
  while (open.length) {
    const [from, to] = open.pop()
    const [[ax, ay], [bx, by]] = [ring[from], ring[to]]
    const size = (bx - ax) ** 2 + (by - ay) ** 2
    let [farthest, index] = [tolerance, 0]
    for (let i = from + 1; i < to; i++) {
      const [x, y] = ring[i]
      const t = size ? Math.min(1, Math.max(0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / size)) : 0
      const distance = Math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))
      if (distance > farthest) [farthest, index] = [distance, i]
    }
    if (index) {
      keep.add(index)
      open.push([from, index], [index, to])
    }
  }
  return ring.filter((_, i) => keep.has(i)).map(([x, y]) => [Number(x.toFixed(5)), Number(y.toFixed(5))])
}

/** A Polygon or MultiPolygon as a parameter of a URL, simplified as little as it takes to fit in `limit` characters. */
export function polygonParameter ({ type, coordinates }, limit = 7000) {
  const polygons = type === 'Polygon' ? [coordinates] : coordinates
  for (let tolerance = 0.00005; ; tolerance *= 2) {
    const simple = polygons.map(rings => rings.map(ring => thin(ring, tolerance))).filter(([outer]) => outer.length > 3)
      .map(rings => rings.filter(ring => ring.length > 3))
    const text = encodeURIComponent(JSON.stringify({ type: 'MultiPolygon', coordinates: simple }))
    if (text.length <= limit) return text
  }
}

/** "lat, lon" to [lon, lat], null if the text is something else. Swapped values are recognised in Vietnam. */
export function parseCoordinates (text) {
  const match = text.trim().match(/^(-?\d+(?:\.\d+)?)(?:\s*,\s*|\s+)(-?\d+(?:\.\d+)?)$/)
  if (!match) return null
  let [lat, lon] = [Number(match[1]), Number(match[2])]
  if (Math.abs(lat) > 90) [lat, lon] = [lon, lat]
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lon, lat] : null
}

// How deep the positions are in `coordinates`.
const DEPTH = { Point: 0, MultiPoint: 1, LineString: 1, MultiLineString: 2, Polygon: 2, MultiPolygon: 3 }
const isPosition = c => Array.isArray(c) && Number.isFinite(c[0]) && Number.isFinite(c[1]) && Math.abs(c[0]) <= 180 && Math.abs(c[1]) <= 90
const holdsPositions = (c, depth) => depth ? Array.isArray(c) && c.length > 0 && c.every(x => holdsPositions(x, depth - 1)) : isPosition(c)
const isGeometry = g => g?.type === 'GeometryCollection'
  ? Array.isArray(g.geometries) && g.geometries.length > 0 && g.geometries.every(isGeometry)
  : Object.hasOwn(DEPTH, g?.type) && holdsPositions(g.coordinates, DEPTH[g.type])

/** Any GeoJSON object to a list of features with a geometry. Throws when one could not be drawn. */
export function toFeatures (json) {
  if (json?.type === 'FeatureCollection' && Array.isArray(json.features)) return json.features.flatMap(toFeatures)
  if (json?.type === 'Feature') {
    if (!json.geometry || json.geometry.coordinates?.length === 0) return []
    return toFeatures(json.geometry).map(f => ({ ...f, properties: json.properties ?? {} }))
  }
  if (isGeometry(json)) return [{ type: 'Feature', properties: {}, geometry: json }]
  throw new Error('Not GeoJSON')
}

/** [[west, south], [east, north]] of a list of features, null when empty. */
export function bounds (features) {
  const box = [[Infinity, Infinity], [-Infinity, -Infinity]]
  const visit = c => {
    if (typeof c[0] !== 'number') return c.forEach(visit)
    for (const i of [0, 1]) {
      box[0][i] = Math.min(box[0][i], c[i])
      box[1][i] = Math.max(box[1][i], c[i])
    }
  }
  const visitGeometry = g => g.type === 'GeometryCollection' ? g.geometries.forEach(visitGeometry) : visit(g.coordinates)
  features.forEach(f => visitGeometry(f.geometry))
  return box[0][0] === Infinity ? null : box
}
