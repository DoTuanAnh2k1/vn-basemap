import { group } from './model.mjs'

const $ = id => document.getElementById(id)
const dialog = $('library')
const info = text => { $('db-status').textContent = text }

async function request (path, body) {
  const response = await fetch('/api/datasets' + path, {
    cache: 'no-store',
    ...(body && { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  })
  if (response.status === 409) throw Error('Phiên bản đã thay đổi. Lưu tên khác hoặc mở lại bản mới nhất.')
  const data = await response.json().catch(() => { throw Error('Cần máy chủ dữ liệu cục bộ để lưu phiên bản.') })
  if (!response.ok) throw Error(data.error || 'Không thể đọc dữ liệu.')
  return data
}

export function library (current, replace, saved) {
  let name = '', version = 0, latest = 0
  function set (key = '', v = 0, head = v) {
    name = $('dataset').value = key
    version = v
    latest = head
    $('revision-note').value = ''
    $('revision').textContent = name ? `Đang mở ${name} · phiên bản ${version}` : 'Dữ liệu trong phiên hiện tại'
  }

  async function run (task) {
    info('Đang xử lý…')
    dialog.inert = true
    try {
      await task()
      info('')
    } catch (err) { info(err.message) } finally { dialog.inert = false }
  }
  dialog.oncancel = e => { if (dialog.inert) e.preventDefault() }
  $('back').onclick = () => dialog.close()

  async function open (number, head) {
    const key = $('datasets').value
    const data = await request('/' + key + (number ? '/versions/' + number : ''))
    if (await replace(data)) {
      set(key, data.version, head)
      dialog.close()
    }
  }
  async function history () {
    $('history').replaceChildren()
    const key = $('datasets').value
    if (!key) return
    const { versions } = await request('/' + key + '/history')
    for (const item of versions) {
      const btn = document.createElement('button')
      btn.textContent = `Mở v${item.version} · ${item.count} đối tượng · ${new Date(item.updated_at).toLocaleString('vi-VN')}`
      const detail = document.createElement('small')
      const codes = Object.entries(item.stats.by_code).map(([code, total]) => code + ' × ' + total)
      detail.textContent = [item.note, ...codes].filter(Boolean).join(' · ')
      btn.append(detail)
      btn.onclick = () => run(() => open(item.version, versions[0].version))
      $('history').append(btn)
    }
  }
  async function refresh () {
    $('history').replaceChildren()
    $('datasets').replaceChildren()
    $('restore').disabled = true
    const { datasets } = await request('')
    for (const entry of datasets) $('datasets').add(new Option(entry.name, entry.name, false, entry.name === name))
    $('restore').disabled = !datasets.length
    await history()
  }
  $('restore').onclick = () => run(() => open())
  $('datasets').onchange = () => run(history)
  $('publish').onsubmit = e => {
    e.preventDefault()
    run(async () => {
      const key = $('dataset').value
      if (key === name && version !== latest &&
        !confirm(`Lưu nội dung từ v${version} thành phiên bản mới sau v${latest}?`)) return
      const result = await request('/' + key, { version: name === key ? latest : 0, data: current(), note: $('revision-note').value })
      set(key, result.version)
      saved(`Đã lưu ${key} · phiên bản ${version}.`)
      await refresh()
    })
  }
  $('dashboard').onclick = () => {
    const rows = current().features
    const issues = rows.filter(f => group(f) === 'issues')
    const counts = {
      'Tổng đối tượng': rows.length,
      'Lỗi nghi vấn': issues.length,
      'Lỗi chưa rà soát': issues.filter(f => !['confirmed', 'dismissed'].includes(f.properties.review)).length,
      'Biển & tín hiệu': rows.filter(f => group(f) === 'signs').length,
      'Cảnh báo': rows.filter(f => group(f) === 'alerts').length,
      'Đã xác nhận': rows.filter(f => f.properties.review === 'confirmed').length
    }
    $('stats').replaceChildren()
    for (const [label, count] of Object.entries(counts)) {
      const tile = document.createElement('span')
      const n = document.createElement('b')
      n.textContent = count.toLocaleString('vi-VN')
      tile.append(n, label)
      $('stats').append(tile)
    }
    $('persist').disabled = !rows.length
    dialog.showModal()
    run(refresh)
  }
  set()
  return set
}
