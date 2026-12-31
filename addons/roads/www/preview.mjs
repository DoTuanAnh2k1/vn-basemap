// Draw local data without downloading a basemap. Keep longitude and latitude at the same metric scale.
export function preview (container, features, selected, color, select) {
  const rows = features.filter(f => f.geometry)
  container.replaceChildren()
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('width', '100%')
  svg.setAttribute('height', '100%')
  svg.setAttribute('aria-label', 'Sơ đồ tương đối, chưa có bản đồ nền')
  container.append(svg)
  if (!rows.length) return
  const coords = f => f.geometry.type === 'Point' ? [f.geometry.coordinates] : f.geometry.coordinates
  let west = Infinity; let east = -Infinity; let south = Infinity; let north = -Infinity
  for (const f of rows) {
    for (const [x, y] of coords(f)) {
      west = Math.min(west, x)
      east = Math.max(east, x)
      north = Math.max(north, y)
      south = Math.min(south, y)
    }
  }
  const latitude = (north + south) / 2
  const scale = Math.cos(latitude * Math.PI / 180)
  const w = container.clientWidth
  const h = container.clientHeight
  const ratio = Math.min(0.78 * w / Math.max(0.0001, (east - west) * scale), 0.55 * h / Math.max(0.0001, north - south))
  const project = ([x, y]) => [w / 2 + (x - (west + east) / 2) * scale * ratio, h * 0.46 - (y - latitude) * ratio]
  for (const f of rows.sort((a, b) => Number(a.geometry.type === 'Point') - Number(b.geometry.type === 'Point'))) {
    const line = f.geometry.type === 'LineString'
    const el = document.createElementNS(svg.namespaceURI, line ? 'polyline' : 'circle')
    const [x, y] = project(coords(f)[0])
    const style = line
      ? { points: coords(f).map(project).join(' '), stroke: color(f), 'stroke-width': selected === f ? 7 : 4, fill: 'none', 'stroke-linejoin': 'round' }
      : { cx: x, cy: y, r: selected === f ? 11 : 7, fill: color(f), stroke: selected === f ? '#143934' : 'white', 'stroke-width': 3 }
    if (f.properties.kind === 'gps') el.setAttribute('stroke-dasharray', '6 6')
    for (const [key, val] of Object.entries(style)) el.setAttribute(key, val)
    el.style.cursor = 'pointer'
    el.onclick = () => select(f)
    svg.append(el)
  }
}
