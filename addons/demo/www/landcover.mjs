// Reads the land cover tiles of addons/imagery in the browser: the class at a point, the share of each class in an area.
// No dependency, copy it into a page of your own. `source` is the TileJSON: { tiles: [address], maxzoom }.

/** Classes of ESA WorldCover with their official codes and colours. */
export const CLASSES = [
  { code: 10, name: 'Cây thân gỗ', colour: '#006400' },
  { code: 20, name: 'Cây bụi', colour: '#ffbb22' },
  { code: 30, name: 'Đồng cỏ', colour: '#ffff4c' },
  { code: 40, name: 'Đất trồng cây hằng năm', colour: '#f096ff' },
  { code: 50, name: 'Công trình xây dựng', colour: '#fa0000' },
  { code: 60, name: 'Đất trống, ít thực vật', colour: '#b4b4b4' },
  { code: 70, name: 'Băng, tuyết', colour: '#f0f0f0' },
  { code: 80, name: 'Mặt nước thường xuyên', colour: '#0064c8' },
  { code: 90, name: 'Đất ngập nước có cỏ', colour: '#0096a0' },
  { code: 95, name: 'Rừng ngập mặn', colour: '#00cf75' },
  { code: 100, name: 'Rêu, địa y', colour: '#fae6a0' }
]
const SIDE = 256
const MOST_TILES = 64 // read for one area: a large one is measured on a coarser zoom level

const byColour = new Map(CLASSES.map(c => [parseInt(c.colour.slice(1), 16), c]))
const classAtPixel = (pixels, i) => pixels[i + 3] ? byColour.get(pixels[i] << 16 | pixels[i + 1] << 8 | pixels[i + 2]) : undefined

/** Pixels from the north-west corner of the world. */
const project = ([lon, lat], zoom) => [
  (lon + 180) / 360 * 2 ** zoom * SIDE,
  (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * 2 ** zoom * SIDE
]

/** Red, green, blue and opacity of every pixel of a tile. null: no such tile. */
async function readTile (url) {
  const response = await fetch(url)
  if (response.status === 204 || response.status === 404) return null
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const picture = await createImageBitmap(await response.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })
  const context = new OffscreenCanvas(SIDE, SIDE).getContext('2d', { willReadFrequently: true })
  context.drawImage(picture, 0, 0)
  return context.getImageData(0, 0, SIDE, SIDE).data
}

const addressOf = (source, zoom, x, y) => source.tiles[0].replace('{z}', zoom).replace('{x}', x).replace('{y}', y)

/** One of CLASSES, undefined where there is no data. */
export async function classAt (source, at, read = readTile) {
  const [x, y] = project(at, source.maxzoom).map(Math.floor)
  const pixels = await read(addressOf(source, source.maxzoom, Math.floor(x / SIDE), Math.floor(y / SIDE)))
  return pixels ? classAtPixel(pixels, (y % SIDE * SIDE + x % SIDE) * 4) : undefined
}

/** Where row y is inside the rings: [[from, to]]. Holes and the parts of a multipolygon need no special care. */
export function spans (rings, y) {
  const crossings = []
  for (const ring of rings) {
    ring.forEach(([x1, y1], i) => {
      const [x2, y2] = ring[(i + 1) % ring.length]
      if ((y1 <= y) !== (y2 <= y)) crossings.push(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
    })
  }
  crossings.sort((a, b) => a - b)
  return crossings.flatMap((x, i) => i % 2 ? [] : [[x, crossings[i + 1]]])
}

/**
 * Shares of the classes in a GeoJSON Polygon or MultiPolygon, by area on the ground:
 * { zoom, known, shares: Map(class => 0 to 1) }. `known` is the part of the area that has data; the shares are parts of it.
 */
export async function sharesIn (source, { type, coordinates }, read = readTile) {
  const outline = type === 'Polygon' ? coordinates : coordinates.flat()
  let zoom = source.maxzoom + 1
  let rings, west, north, east, south
  do {
    zoom--
    rings = outline.map(ring => ring.map(at => project(at, zoom)))
    const all = rings.flat()
    const limit = (axis, choose) => all.reduce((found, at) => choose(found, at[axis]), all[0][axis])
    ;[west, north, east, south] = [limit(0, Math.min), limit(1, Math.min), limit(0, Math.max), limit(1, Math.max)].map(v => Math.floor(v / SIDE))
  } while (zoom && (east - west + 1) * (south - north + 1) > MOST_TILES)

  const sums = new Map()
  let whole = 0
  await Promise.all(Array.from({ length: (east - west + 1) * (south - north + 1) }, async (_, n) => {
    const x = west + n % (east - west + 1)
    const y = north + Math.floor(n / (east - west + 1))
    const rows = Array.from({ length: SIDE }, (_, row) => spans(rings, y * SIDE + row + 0.5)
      // Pixels whose middle is inside.
      .map(span => span.map(v => Math.min(SIDE, Math.max(0, Math.ceil(v - x * SIDE - 0.5))))).filter(([from, to]) => from < to))
    if (!rows.some(row => row.length)) return
    const pixels = await read(addressOf(source, zoom, x, y))
    rows.forEach((row, j) => {
      // A pixel covers less ground the further it is from the equator.
      const size = 1 / Math.cosh(Math.PI * (1 - 2 * (y + (j + 0.5) / SIDE) / 2 ** zoom)) ** 2
      for (const [from, to] of row) {
        whole += (to - from) * size
        for (let i = from; pixels && i < to; i++) {
          const found = classAtPixel(pixels, (j * SIDE + i) * 4)
          if (found) sums.set(found, (sums.get(found) ?? 0) + size)
        }
      }
    })
  }))
  const seen = [...sums.values()].reduce((total, size) => total + size, 0)
  return { zoom, known: whole ? seen / whole : 0, shares: new Map([...sums].map(([found, size]) => [found, size / seen])) }
}
