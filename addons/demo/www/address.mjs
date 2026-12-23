// What the answers of the address add-on mean. address-panel.mjs shows them.

/** What to say of one address, and of the rows of a file. */
export const STATUSES = {
  exact: ['Địa chỉ mới', 'Đổi được'],
  already_new: ['Đây đã là địa chỉ mới', 'Đã là địa chỉ mới'],
  geocoded: ['Có thể là địa chỉ này, cần kiểm lại', 'Đoán theo bản đồ, cần kiểm lại'],
  ambiguous: ['Chưa rõ địa chỉ mới', 'Chưa rõ, cần chọn giữa các khả năng'],
  not_found: ['Không nhận ra địa chỉ này', 'Không nhận ra']
}
const SETTLED = ['exact', 'already_new', 'geocoded']
/** What to add when one of several candidates is shown on the map. */
const ONE_OF_SEVERAL = 'Mới là một khả năng, chưa chắc là địa chỉ đúng.'
const unreadable = () => new Error('kết quả không đọc được')

/** { title, note, found, othersTitle, others }, with `detail` and `doubt` for each address. `found` is null unless the add-on settled on one address. */
export function describe (answer) {
  const { status, candidates, note } = answer ?? {}
  if (!Object.hasOwn(STATUSES, status) || !Array.isArray(candidates) || !candidates.every(c => c?.address)) throw unreadable()
  const all = candidates.map(c => ({ ...c, street: answer.street ?? '', detail: c.old ? `Từ ${c.old}${c.part ? `: ${c.part}` : ''}` : '' }))
  const found = SETTLED.includes(status) ? all.find(c => c.address === answer.address) : null
  if (found === undefined || (status === 'ambiguous' && !all.length)) throw unreadable()
  for (const c of all) c.doubt = c !== found ? ONE_OF_SEVERAL : status === 'geocoded' ? STATUSES[status][0] + '.' : ''
  let [title] = STATUSES[status]
  if (status === 'ambiguous') title = all.length > 1 ? `${title}: có ${all.length} khả năng` : 'Chưa chắc chắn, cần kiểm lại'
  return {
    title,
    note: note ?? '',
    found,
    othersTitle: { already_new: 'Nếu đây là địa chỉ cũ:', geocoded: 'Khả năng khác:' }[status] ?? '',
    others: all.filter(c => c !== found)
  }
}

// ---------- Position ----------

const lower = text => text.normalize('NFC').toLowerCase().trim()
const UNIT = /^(phường|xã|thị trấn|đặc khu|quần đảo|tỉnh|thành phố) /
const STREET = /^(đường|phố) /
const HOUSE = /^(?:số\s+)?(?:nhà\s+)?(\d[\p{L}\d/.-]*)\s+/iu
// Accents count: Xã Thanh An and Xã Thạnh An are in the same province. The type does not: OpenStreetMap may be older or
// newer than the table, and no province has two communes that differ only in it.
const sameUnit = (a, b) => lower(a).replace(UNIT, '') === lower(b).replace(UNIT, '')

/** How much of an address a search result is: 'house', 'street', 'commune', or '' when it is somewhere else. */
function precisionOf ({ text }, { street, commune, province }) {
  const parts = text.split(',').map(lower)
  const at = parts.findIndex((part, i) => UNIT.test(part) && sameUnit(part, commune) && parts.slice(i + 1).some(p => sameUnit(p, province)))
  const before = parts.slice(0, Math.max(at, 0))
  for (const part of street.split(',').map(lower)) {
    const road = part.replace(HOUSE, '').replace(STREET, '')
    if (before.some(p => p.replace(STREET, '') === road)) return before.includes(part.match(HOUSE)?.[1]) ? 'house' : 'street'
  }
  return at === 0 ? 'commune' : ''
}

/** { place, precision } of the best result, {} when none fits. `search` gives [{ text, lon, lat, box }]. */
export async function findPosition (candidate, search) {
  const { address, street, commune, province } = candidate
  const road = street.split(',').at(-1).trim().replace(HOUSE, '')
  const queries = [address, [road, commune, province].filter(Boolean).join(', '), `${commune}, ${province}`]
  let best = {}
  for (const query of new Set(queries)) {
    const found = await search(query)
    for (const precision of ['house', 'street', 'commune']) {
      const place = found.find(p => precisionOf(p, candidate) === precision)
      if (!place) continue
      if (precision !== 'commune') return { place, precision }
      best = { place, precision }
    }
  }
  return best
}

// ---------- CSV ----------

const ADDED = 8 // columns that the add-on appends, the first is the status
const MAX_REST = 1 << 20 // characters. The add-on refuses cells this long

/** Counts the rows of a converted file while it arrives in pieces: push(text), then end(). */
export function countRows () {
  const result = { columns: null, rows: 0, counts: {} }
  let rest = ''
  let row = []
  let cell = null // expression for the next cell, once the delimiter is known

  function finishRow () {
    if (result.columns) {
      const status = row.at(-ADDED) // from the end: a row may be longer than the header
      result.counts[status] = (result.counts[status] ?? 0) + 1
      result.rows++
    } else {
      result.columns = row.slice(0, -ADDED)
    }
    row = []
  }

  return {
    result,
    push (text) {
      rest += text
      const delimiter = cell ? null : rest.match(/([,;\t])kha_nang\1ghi_chu\r\n/)?.[1]
      if (delimiter) cell = new RegExp(`(?:"([^"]*(?:""[^"]*)*)"|([^${delimiter}"\\r\\n]*))(${delimiter}|\\r\\n)`, 'y')
      let done = 0
      for (let match; cell && (match = cell.exec(rest));) {
        row.push(match[1]?.replaceAll('""', '"') ?? match[2])
        done = cell.lastIndex
        if (match[3] === '\r\n') finishRow()
      }
      rest = rest.slice(done)
      if (rest.length > MAX_REST) throw unreadable()
    },
    end () {
      if (!result.columns || rest || row.length) throw unreadable()
      return result
    }
  }
}
