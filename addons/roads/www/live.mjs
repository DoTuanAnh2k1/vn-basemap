import { alerts, group } from './model.mjs'

// Distances match alerts.py for short routes. Event points mark the beginning of the warning window.
export function routeMonitor (rows) {
  const routes = rows.filter(f => group(f) === 'matched' && f.geometry?.type === 'LineString' && !f.properties.sample)
  if (routes.length !== 1) throw Error('Cần một đường đã khớp GPS thật, không dùng dữ liệu mẫu.')
  const line = routes[0].geometry.coordinates
  const scale = 111195 * Math.cos(line[0][1] * Math.PI / 180)
  const segments = []
  const offsets = [0]
  for (let i = 1; i < line.length; i++) {
    const [x, y] = line[i - 1]
    const dx = (line[i][0] - x) * scale
    const dy = (line[i][1] - y) * 111195
    const len = Math.hypot(dx, dy)
    if (len) segments.push({ x, y, dx, dy, len, at: offsets[i - 1] })
    offsets.push(offsets[i - 1] + len)
  }
  const windows = []
  for (const f of alerts(rows)) {
    const { index, review, sample, distance_m: distance } = f.properties
    if (sample || ![false, 'confirmed'].includes(review) || f.geometry?.type !== 'Point' ||
      !Number.isInteger(index) || !line[index] || !Number.isFinite(distance) || distance < 0) continue
    const [x, y] = f.geometry.coordinates
    if (Math.abs(line[index][0] - x) + Math.abs(line[index][1] - y) > 0.000002) continue
    windows.push({ f, start: offsets[index], end: offsets[index] + distance })
  }
  if (!segments.length || !windows.length) throw Error('Cần sự kiện đã xác minh trùng với đường đã khớp.')
  windows.sort((a, b) => a.end - b.end)
  return ({ longitude, latitude, accuracy }) => {
    if (![longitude, latitude, accuracy].every(Number.isFinite) || accuracy > 30 || accuracy < 0) return { error: 'GPS thiếu chính xác' }
    const hits = []
    for (const { x, y, dx, dy, len, at } of segments) {
      const a = (longitude - x) * scale
      const b = (latitude - y) * 111195
      const t = Math.max(0, Math.min(1, (a * dx + b * dy) / (len * len)))
      const gap = Math.hypot(a - dx * t, b - dy * t)
      if (gap <= 30) hits.push({ gap, offset: at + t * len })
    }
    if (!hits.length) return { error: 'Ngoài tuyến' }
    const best = hits.sort((a, b) => a.gap - b.gap)[0]
    if (hits.some(h => h.gap <= best.gap + accuracy && Math.abs(h.offset - best.offset) > 50)) return { error: 'Vị trí trên tuyến chưa rõ' }
    const next = windows.find(w => best.offset >= w.start && best.offset <= w.end)
    return next ? { event: next.f, remaining: Math.round(next.end - best.offset) } : {}
  }
}

export function liveGPS (rows, label, pause) {
  const button = document.getElementById('live')
  const note = document.getElementById('gps-status')
  const initial = note.textContent
  let watch = null
  function stop (text = initial) {
    if (watch !== null) navigator.geolocation.clearWatch(watch)
    watch = null
    button.textContent = 'Bật GPS'
    button.setAttribute('aria-pressed', 'false')
    note.textContent = text
    for (const id of ['step', 'play', 'alert', 'position']) document.getElementById(id).hidden = false
  }
  button.onclick = () => {
    if (watch !== null) return stop()
    if (!navigator.geolocation) return stop('Cần trình duyệt có GPS và localhost hoặc HTTPS.')
    try {
      const evaluate = routeMonitor(rows())
      pause()
      note.textContent = 'Đang chờ GPS…'
      button.textContent = 'Dừng GPS'
      button.setAttribute('aria-pressed', 'true')
      for (const id of ['step', 'play', 'alert', 'position']) document.getElementById(id).hidden = true
      const id = navigator.geolocation.watchPosition(({ coords }) => {
        if (id !== watch) return
        const { event, remaining, error } = evaluate(coords)
        const text = event ? label(event) + ' · ~' + remaining + ' m' : error || 'Không có sự kiện gần'
        note.textContent = text + ' · GPS ±' + Math.ceil(coords.accuracy) + ' m · Chỉ mô phỏng theo chiều tuyến, không dùng khi lái xe.'
      }, () => { if (watch === id) stop('Không nhận được GPS. Kiểm tra quyền vị trí.') },
      { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 })
      watch = id
    } catch (err) { stop(err.message) }
  }
  window.addEventListener('pagehide', () => stop())
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop() })
  return stop
}
