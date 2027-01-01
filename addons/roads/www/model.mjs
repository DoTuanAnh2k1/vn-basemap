/** Keep original feature properties for round trips. MapLibre receives only a numeric row index. */
export function parseGeoJSON (data) {
  const rows = data?.type === 'FeatureCollection' ? data.features : [data]
  const point = p => Array.isArray(p) && p.length >= 2 && p.every(Number.isFinite) &&
    Math.abs(p[0]) <= 180 && Math.abs(p[1]) <= 90
  if (!Array.isArray(rows)) throw new Error('Thiếu danh sách features.')
  return rows.map((f, i) => {
    const g = f?.geometry
    const p = f?.properties ?? {}
    if (f?.type !== 'Feature' || typeof p !== 'object' || Array.isArray(p) ||
      !(g === null || (g?.type === 'Point' && point(g.coordinates)) ||
        (g?.type === 'LineString' && Array.isArray(g.coordinates) && g.coordinates.length >= 2 && g.coordinates.every(point)))) {
      throw new Error(`Đối tượng ${i + 1} cần điểm, đường hoặc hình học null (GeoJSON WGS84).`)
    }
    return { ...f, properties: p }
  })
}

export function group ({ properties: p, geometry }) {
  if (typeof p.message === 'string' && Number.isFinite(p.index)) return 'alerts'
  if (p.kind === 'route' && p.code === 'ok') return 'roads'
  if (p.code) return 'issues'
  if (p.kind === 'gps' || p.kind === 'matched') return p.kind
  return geometry?.type === 'LineString' ? 'roads' : 'signs'
}

export function alerts (rows) {
  return rows.filter(f => group(f) === 'alerts').sort((a, b) => a.properties.index - b.properties.index)
}

// A saved event is a snapshot. Changing its source never verifies an old snapshot.
export function invalidateAlerts (rows, sign) {
  const id = sign.id ?? sign.properties.osm_id
  let count = 0
  for (const event of alerts(rows)) {
    const p = event.properties
    if (String(p.source_id ?? '') !== String(id ?? '')) continue
    if (p.review !== false && p.review !== 'confirmed') continue
    p.review = true
    p.stale = true
    count++
  }
  return count
}
