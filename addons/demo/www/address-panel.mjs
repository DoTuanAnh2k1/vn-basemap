// Address box of the demo page. What the answers mean is in address.mjs.
import { countRows, describe, findPosition, STATUSES } from './address.mjs'

const $ = id => document.getElementById(id)
const say = (id, text) => { $(id).textContent = text }
const number = n => n.toLocaleString('vi-VN')

/** Children are elements or text, never HTML. */
function make (tag, properties, ...children) {
  const element = Object.assign(document.createElement(tag), properties)
  element.append(...children.filter(Boolean))
  return element
}

async function copy (text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // Browsers have no clipboard on plain http, except on localhost.
    const area = make('textarea', { value: text })
    const focused = document.activeElement
    document.body.append(area)
    area.select()
    const done = document.execCommand('copy')
    area.remove()
    focused?.focus()
    return done
  }
}

/**
 * url: the add-on. getJson(url). findPlaces(query): search of the page, null when there is none.
 * newest(): a function that turns false once the map shows something else. show(place, text, zoom).
 */
export function startAddress ({ url, getJson, findPlaces, newest, show }) {
  // ---------- One address ----------

  let turn = 0 // a slow answer must not replace a newer one

  async function locate (candidate, tell) {
    const wanted = newest()
    const { commune } = candidate
    tell('Đang tìm vị trí...')
    try {
      const { place, precision } = await findPosition(candidate, findPlaces)
      if (!wanted()) return tell('')
      if (!place) return tell('Không tìm thấy vị trí trên bản đồ.')
      const [where, zoom] = {
        house: ['Vị trí số nhà theo OpenStreetMap, nên kiểm lại.', 17],
        street: [`Chỉ tìm được tuyến đường trong ${commune}, không phải đúng số nhà.`, 16],
        commune: [`Vị trí chung của ${commune}, không phải đúng địa chỉ.`, commune.startsWith('Đặc khu') ? 8 : 12]
      }[precision]
      tell(where)
      show(place, [candidate.address, candidate.doubt, where].filter(Boolean).join('\n'), zoom)
    } catch (error) {
      tell(wanted() ? `Không tìm được vị trí: ${error.message}` : '')
    }
  }

  function addressBox (candidate, name) {
    const status = make('p', { role: 'status' })
    const copyButton = make('button', { type: 'button' }, 'Chép')
    copyButton.onclick = async () => {
      copyButton.textContent = await copy(candidate.address) ? 'Đã chép' : 'Không chép được'
      setTimeout(() => { copyButton.textContent = 'Chép' }, 2000)
    }
    const mapButton = findPlaces && make('button', { type: 'button' }, 'Xem trên bản đồ')
    if (mapButton) mapButton.onclick = () => locate(candidate, text => { status.textContent = text })
    return make('div', { className: `place ${name}` }, make('span', {}, candidate.address), candidate.detail && make('small', {}, candidate.detail),
      make('div', { className: 'row' }, copyButton, mapButton), status)
  }

  async function convert (event) {
    event.preventDefault()
    const id = ++turn
    const query = $('address-query').value.split('\n').map(line => line.trim()).filter(Boolean).join(', ')
    $('address-answer').replaceChildren()
    say('address-status', query ? 'Đang đổi...' : '')
    if (!query) return
    try {
      const { title, note, found, othersTitle, others } = describe(await getJson(`${url}/convert?q=${encodeURIComponent(query)}`))
      if (id !== turn) return
      say('address-status', title)
      $('address-answer').append(...[
        found && addressBox(found, 'found'),
        note && make('p', {}, note),
        others.length && othersTitle && make('p', {}, othersTitle),
        ...others.map(candidate => addressBox(candidate, 'candidate'))
      ].filter(Boolean))
      $('address-status').scrollIntoView()
    } catch (error) {
      if (id === turn) say('address-status', `Không đổi được: ${error.message}`)
    }
  }

  // ---------- A CSV file ----------

  let job = null // the conversion that runs, an AbortController
  let file

  function clearFile (text) {
    say('address-file-status', text)
    $('address-counts').replaceChildren()
    if ($('address-save').href) URL.revokeObjectURL($('address-save').href)
    $('address-save').removeAttribute('href')
    for (const id of ['address-save', 'address-again', 'address-columns', 'address-stop']) $(id).hidden = true
  }

  function askColumns (names, text) {
    clearFile(text)
    const picked = [] // in the order of the clicks
    const order = make('p', {})
    const go = make('button', { type: 'button', disabled: true, onclick: () => convertFile(picked) }, 'Đổi')
    const boxes = [...new Set(names)].filter(Boolean).map(name => {
      const input = make('input', { type: 'checkbox', value: name })
      input.onchange = () => {
        if (input.checked) picked.push(name)
        else picked.splice(picked.indexOf(name), 1)
        go.disabled = !picked.length
        order.textContent = picked.length > 1 ? `Ghép theo thứ tự: ${picked.join(', ')}` : ''
      }
      const twice = names.indexOf(name) !== names.lastIndexOf(name)
      return make('label', {}, input, ` ${name}`, twice && ' (cột đầu tiên có tên này)')
    })
    $('address-columns').replaceChildren(
      make('legend', {}, 'Cột nào là địa chỉ?'), make('small', {}, 'Địa chỉ ở nhiều cột thì chọn lần lượt từ số nhà đến tỉnh.'),
      make('div', {}, ...boxes), order, go)
    $('address-columns').hidden = false
    $('address-file-status').scrollIntoView()
  }

  function showResult ({ columns, rows, counts }, blob) {
    clearFile(rows ? `Xong ${number(rows)} dòng của ${file.name}.` : `${file.name} chỉ có dòng tiêu đề.`)
    const known = Object.keys(STATUSES)
    const order = status => known.includes(status) ? known.indexOf(status) : known.length
    $('address-counts').append(...Object.keys(counts).sort((a, b) => order(a) - order(b)).map(status =>
      make('li', {}, make('b', {}, number(counts[status])), ` ${known.includes(status) ? STATUSES[status][1] : ''} (${status})`)))
    if (counts.ambiguous) $('address-counts').append(make('li', {}, make('small', {}, 'Dòng chưa rõ để trống địa chỉ mới, xem cột kha_nang và ghi_chu.')))
    $('address-again').hidden = !rows
    $('address-again').onclick = () => askColumns(columns, '')
    $('address-save').hidden = !rows
    $('address-save').href = URL.createObjectURL(blob)
    $('address-save').download = `${file.name.replace(/\.[^.]*$/, '')}-moi.csv`
  }

  async function convertFile (columns = []) {
    job?.abort()
    const mine = job = new AbortController()
    const name = file.name
    const counter = countRows()
    let answered = false
    clearFile(`Đang gửi ${name}...`)
    $('address-stop').hidden = false
    try {
      // As plain text the browser does not ask the add-on for permission first, a question that it does not know.
      const body = file.slice(0, file.size, 'text/plain')
      const query = new URLSearchParams(columns.map(column => ['column', column]))
      const response = await fetch(`${url}/batch?${query}`, { method: 'POST', body, signal: mine.signal })
      answered = true
      if (!response.ok) {
        const { error, columns: names } = await response.json().catch(() => ({}))
        if (job !== mine) return
        if (names?.length) return askColumns(names, columns.length ? error : `Không tự nhận ra cột địa chỉ của ${name}.`)
        return clearFile(`Không đổi được ${name}: ${error ?? `dịch vụ báo lỗi HTTP ${response.status}`}`)
      }
      const decoder = new TextDecoder()
      const reader = response.body.getReader()
      const pieces = []
      let rested = performance.now()
      for (let part; !(part = await reader.read()).done;) {
        pieces.push(part.value)
        counter.push(decoder.decode(part.value, { stream: true }))
        if (performance.now() - rested < 25) continue
        if (job !== mine) return
        say('address-file-status', `Đang đổi ${name}: ${number(counter.result.rows)} dòng...`)
        await new Promise(resolve => setTimeout(resolve)) // let the page breathe
        rested = performance.now()
      }
      if (job === mine) showResult(counter.end(), new Blob(pieces, { type: 'text/csv' }))
    } catch (error) { // a TypeError when the connection fails
      if (job !== mine) return
      const rows = number(counter.result.rows)
      if (error.name !== 'TypeError') return clearFile(`Không đổi được ${name}: ${error.message}`)
      clearFile(answered
        ? `Kết quả của ${name} bị đứt sau khoảng ${rows} dòng. Xem các dòng tiếp theo có ô nào thiếu dấu ngoặc kép, rồi thử lại.`
        : `Không gửi được ${name}. File có thể quá lớn hoặc vừa bị sửa, hoặc tiện ích address đã tắt.`)
    } finally {
      if (job === mine) $('address-stop').hidden = true
    }
  }

  // ---------- Start ----------

  say('address-host', new URL(url).host)
  $('address-form').onsubmit = convert
  // Enter and Escape belong to the drawing tools elsewhere on the page.
  $('address').onkeydown = event => {
    event.stopPropagation()
    // Not the Enter that ends a word in a Vietnamese input method.
    if (event.target !== $('address-query') || event.key !== 'Enter' || event.shiftKey || event.isComposing) return
    event.preventDefault()
    $('address-form').requestSubmit()
  }
  $('address-choose').onclick = () => $('address-file').click()
  $('address-file').onchange = () => {
    const [chosen] = $('address-file').files
    $('address-file').value = ''
    if (!chosen) return
    file = chosen
    convertFile()
  }
  $('address-stop').onclick = () => {
    job.abort()
    job = null
    clearFile(`Đã dừng đổi ${file.name}.`)
  }
}
