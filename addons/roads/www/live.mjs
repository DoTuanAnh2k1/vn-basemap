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
  const blocked = new Set()
  for (const f of rows) {
    if (group(f) !== 'signs') continue
    const p = f.properties
    const id = f.id ?? p.osm_id
    const confirmed = 'review' in p ? p.review === 'confirmed' : p.reviewed === true
    if (id != null && (!confirmed || p.sample || ['ambiguous', 'unmatched'].includes(p.link_status))) {
      blocked.add(String(id))
    }
  }
  const windows = []
  for (const f of alerts(rows)) {
    const { index, review, sample, distance_m: distance } = f.properties
    if (f.properties.stale || blocked.has(String(f.properties.source_id))) continue
    if (sample || ![false, 'confirmed'].includes(review) || f.geometry?.type !== 'Point' ||
      !Number.isInteger(index) || !line[index] || !Number.isFinite(distance) || distance < 0) continue
    const [x, y] = f.geometry.coordinates
    if (Math.abs(line[index][0] - x) + Math.abs(line[index][1] - y) > 0.000002) continue
    windows.push({ f, start: offsets[index], end: offsets[index] + distance })
  }
  if (!segments.length || !windows.length) throw Error('Cần sự kiện đã xác minh trùng với đường đã khớp.')
  windows.sort((a, b) => a.end - b.end)
  let anchor = null
  let reverse = null
  function lost (error) {
    anchor = null
    reverse = null
    return { error }
  }
  return ({ longitude, latitude, accuracy, heading, speed }) => {
    if (![longitude, latitude, accuracy].every(Number.isFinite) || accuracy > 30 || accuracy < 0) return lost('GPS thiếu chính xác')
    const hits = []
    for (const { x, y, dx, dy, len, at } of segments) {
      const a = (longitude - x) * scale
      const b = (latitude - y) * 111195
      const t = Math.max(0, Math.min(1, (a * dx + b * dy) / (len * len)))
      const gap = Math.hypot(a - dx * t, b - dy * t)
      if (gap <= 30) hits.push({ gap, offset: at + t * len, bearing: Math.atan2(dx, dy) })
    }
    if (!hits.length) return lost('Ngoài tuyến')
    const best = hits.sort((a, b) => a.gap - b.gap)[0]
    if (hits.some(h => h.gap <= best.gap + accuracy && Math.abs(h.offset - best.offset) > 50)) return lost('Vị trí trên tuyến chưa rõ')
    // GPS course is clockwise from north. At a shared vertex either tangent is valid.
    const course = Number.isFinite(heading) && heading >= 0 && heading < 360 &&
      (speed == null || (Number.isFinite(speed) && speed >= 1))
    if (course) {
      const radians = heading * Math.PI / 180
      const nearby = hits.filter(h => h.gap <= best.gap + 1 && Math.abs(h.offset - best.offset) <= 2)
      const aligned = h => Math.cos(radians - h.bearing)
      if (nearby.every(h => aligned(h) < -0.5)) reverse = true
      else if (nearby.some(h => aligned(h) >= 0.5)) reverse = false
      else return lost('Hướng di chuyển chưa rõ')
      anchor = { offset: best.offset, accuracy }
    } else if (!anchor) {
      anchor = { offset: best.offset, accuracy }
    } else if (Math.abs(best.offset - anchor.offset) > Math.max(8, accuracy + anchor.accuracy)) {
      // Compare against a fixed reference so small movements accumulate beyond GPS jitter.
      reverse = best.offset < anchor.offset
      anchor = { offset: best.offset, accuracy }
    }
    if (reverse === null) return { error: 'Đang xác định hướng di chuyển' }
    if (reverse) return { error: 'Đang đi ngược chiều tuyến' }
    const events = []
    let end = Infinity
    for (const w of windows) {
      // Replay distances are rounded to decimetres, sometimes from different vertices.
      if (w.end - end > 0.100001) break
      if (best.offset < w.start || best.offset > w.end) continue
      end = Math.min(end, w.end)
      events.push(w.f)
    }
    return events.length ? { event: events[0], events, remaining: Math.round(end - best.offset) } : {}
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
        const { events, remaining, error } = evaluate(coords)
        const text = events ? events.map(f => label(f)).join(' · ') + ' · ~' + remaining + ' m' : error || 'Không có sự kiện gần'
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
