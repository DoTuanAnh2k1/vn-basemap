// The page of the API. Paths, parameters, limits and fields come from openapi.json, only the Vietnamese titles are here.
const TEXTS = {
  search_places: ['Tìm địa điểm', 'Tìm địa danh, đường, địa chỉ theo tên, kết quả hợp nhất đứng đầu.'],
  get_address: ['Địa chỉ của một toạ độ', 'Địa chỉ hoặc đối tượng có tên gần toạ độ nhất.'],
  locate: ['Xã, tỉnh của một toạ độ', 'Đơn vị hành chính có ranh giới chứa toạ độ, kể cả trên biển.'],
  find_nearby: ['Điểm xung quanh', 'Quán, cây xăng, máy ATM… quanh một toạ độ, gần trước xa sau.'],
  get_route: ['Tìm đường', 'Đường đi nhanh nhất giữa hai điểm, kèm chỉ dẫn từng bước.'],
  get_isochrone: ['Vùng đi tới được', 'Vùng tới được từ một điểm trong thời gian cho trước.'],
  get_matrix: ['Bảng khoảng cách', 'Quãng đường và thời gian từ mỗi điểm đi tới mỗi điểm đến.'],
  convert_address: ['Đổi địa chỉ cũ sang mới', 'Địa chỉ trước 1/7/2025 sang đơn vị hiện nay. Có nhiều khả năng thì trả về tất cả, không tự chọn.'],
  convert_addresses: ['Đổi một danh sách địa chỉ', 'Như trên, tối đa 100 địa chỉ một lần.'],
  vn2000_to_wgs84: ['VN-2000 sang WGS 84', 'X là toạ độ Bắc, Y là toạ độ Đông, như trong hồ sơ địa chính. Sai số khoảng 1 m.'],
  wgs84_to_vn2000: ['WGS 84 sang VN-2000', 'Chiều ngược lại.'],
  list_provinces: ['Danh sách tỉnh, thành phố', '34 tỉnh, thành phố hiện nay và mã.'],
  list_communes: ['Danh sách xã, phường của một tỉnh', 'Xã, phường, đặc khu và mã.'],
  get_status: ['Tiện ích đang chạy', 'Tiện ích chưa chạy thì các đường dẫn của nó trả lỗi 503, phần còn lại vẫn dùng được.']
}
const LONGEST = 20000 // characters of an answer to show

const $ = id => document.getElementById(id)

/** element('a', { href: '#x' }, 'text', child) */
function element (name, attributes = {}, ...children) {
  const e = document.createElement(name)
  for (const [key, value] of Object.entries(attributes)) if (value !== false) e.setAttribute(key, value)
  e.append(...children)
  return e
}

/** English text of openapi.json, with `code`. */
const english = text => element('span', { lang: 'en' }, ...text.split('`').map((part, i) => i % 2 ? element('code', {}, part) : part))

let spec
function resolve (node) {
  while (node.$ref) {
    const { $ref, ...rest } = node
    node = { ...$ref.slice(2).split('/').reduce((at, key) => at[key], spec), ...rest }
  }
  return node
}

// ---------- Parameters ----------

function limits (schema) {
  const { minimum, maximum, maxLength, default: preset } = schema
  return [
    minimum !== undefined && `${minimum} đến ${maximum}`,
    maxLength && `tối đa ${maxLength} ký tự`,
    preset !== undefined && `mặc định ${preset}`
  ].filter(Boolean).join(', ')
}

function parameterRow (parameter, operation) {
  const schema = resolve(parameter.schema)
  const id = `${operation.operationId}-${parameter.name}`
  const choices = schema.enum ?? (schema.type === 'boolean' && [false, true])
  const input = choices
    ? element('select', { id, name: parameter.name }, ...choices.map(value => element('option', { selected: value === parameter.example && '' }, String(value))))
    : element('input', { id, name: parameter.name, value: parameter.example, autocomplete: 'off', spellcheck: 'false', inputmode: { number: 'decimal', integer: 'numeric' }[schema.type] ?? 'text' })
  const about = element('small', {}, english(parameter.description ?? schema.description))
  const more = limits(schema)
  if (more) about.append(` (${more})`)
  return element('div', { class: 'parameter' },
    element('label', { for: id }, element('code', {}, parameter.name), parameter.required ? element('abbr', { title: 'bắt buộc' }, '*') : ''), input, about)
}

// ---------- Fields of an answer ----------

/** [[path, type, description]] of everything in a schema. */
function fields (schema, path = '') {
  schema = resolve(schema)
  if (schema.oneOf) {
    const { oneOf: [first], ...rest } = schema
    const [own, ...below] = fields({ ...resolve(first), ...rest }, path)
    return [[own[0], `${own[1]} | null`, own[2]], ...below]
  }
  const row = [path, [schema.type].flat().join(' | '), schema.description ?? '']
  // GeoJSON is known, and has arrays in arrays.
  if (path.endsWith('geometry') || schema.items === undefined) return [row, ...Object.entries(path.endsWith('geometry') ? {} : schema.properties ?? {}).flatMap(([name, child]) => fields(child, path ? `${path}.${name}` : name))]
  const [item, ...below] = fields(schema.items, `${path}[]`)
  return [[path, `${item[1]}[]`, row[2] || item[2]], ...below]
}

function fieldTable (schema) {
  const rows = fields(schema).slice(1).map(([path, type, description]) =>
    element('tr', {}, element('td', {}, element('code', {}, path)), element('td', {}, type), element('td', {}, english(description))))
  return element('details', {}, element('summary', {}, 'Các trường trong kết quả'), element('div', { class: 'scroll' }, element('table', {},
    element('thead', {}, element('tr', {}, ...['Trường', 'Kiểu', 'Nghĩa'].map(text => element('th', {}, text)))), element('tbody', {}, ...rows))))
}

// ---------- Trying it ----------

const quoted = text => `'${text.replaceAll("'", "'\\''")}'`

/** { url, options, command } of what the form has. */
function requestOf (form, path, method) {
  const values = [...new FormData(form)].filter(([name, value]) => name !== 'body' && value !== '')
  const query = new URLSearchParams()
  for (const [name, value] of values) {
    if (path.includes(`{${name}}`)) path = path.replace(`{${name}}`, encodeURIComponent(value))
    else query.append(name, value)
  }
  // Next to this page, which may be below a path of the gateway.
  const url = new URL(`.${path}${query.size ? `?${query}` : ''}`, document.baseURI).href
  if (method === 'get') return { url, options: {}, command: `curl ${quoted(url)}` }
  const body = form.elements.body.value
  const headers = { 'Content-Type': 'application/json' }
  return { url, options: { method: 'POST', headers, body }, command: `curl -H 'Content-Type: application/json' -d ${quoted(body)} ${quoted(url)}` }
}

function pretty (text) {
  try { text = JSON.stringify(JSON.parse(text), null, 2) } catch {}
  return text.length > LONGEST ? `${text.slice(0, LONGEST)}\n… còn ${(text.length - LONGEST).toLocaleString('vi')} ký tự` : text
}

async function send (form, path, method, output) {
  const { url, options, command } = requestOf(form, path, method)
  output.command.textContent = command
  output.line.textContent = 'Đang chờ…'
  output.body.textContent = ''
  output.box.hidden = false
  const id = output.last = (output.last ?? 0) + 1
  const started = performance.now()
  let line, body
  try {
    const response = await fetch(url, options)
    body = pretty(await response.text())
    line = `HTTP ${response.status}, ${Math.round(performance.now() - started)} ms`
    output.line.className = response.ok ? 'good' : 'bad'
  } catch {
    line = 'Không kết nối được tới máy chủ.'
    body = ''
    output.line.className = 'bad'
  }
  if (id !== output.last) return // a newer one is on its way
  output.line.textContent = line
  output.body.textContent = body
}

function present (path, method, operation) {
  const [title, sentence] = TEXTS[operation.operationId] ?? [operation.summary, operation.description]
  const form = element('form', { autocomplete: 'off' }, ...(operation.parameters ?? []).map(p => parameterRow(p, operation)))
  if (operation.requestBody) {
    const { example } = operation.requestBody.content['application/json']
    const id = `${operation.operationId}-body`
    form.append(element('label', { for: id }, 'Nội dung gửi đi (JSON)'), element('textarea', { id, name: 'body', rows: 9, spellcheck: 'false' }, JSON.stringify(example, null, 2)))
  }
  form.append(element('button', {}, 'Gửi thử'))
  const output = { command: element('code'), line: element('p', { role: 'status' }), body: element('pre', { class: 'answer', tabindex: '0', 'aria-label': 'Kết quả' }) }
  output.box = element('div', { class: 'output', hidden: '' }, element('pre', { class: 'command' }, output.command), output.line, output.body)
  form.addEventListener('submit', event => {
    event.preventDefault()
    send(form, path, method, output)
  })
  const { example, schema } = operation.responses[200].content['application/json']
  return element('article', { id: operation.operationId },
    element('h2', {}, title),
    element('p', { class: 'path' }, element('b', {}, method.toUpperCase()), ' ', element('code', {}, path),
      operation['x-addon'] ? element('span', { class: 'addon', 'data-addon': operation['x-addon'] }, `cần ${operation['x-addon']}`) : ''),
    element('p', {}, sentence),
    element('p', { class: 'description' }, english(operation.description)),
    form, output.box, fieldTable(schema),
    example ? element('details', {}, element('summary', {}, 'Kết quả mẫu'), element('pre', {}, JSON.stringify(example, null, 2))) : '')
}

// ---------- The page ----------

async function showAddons () {
  const response = await fetch('v1/status').catch(() => null)
  if (!response?.ok) return
  const { addons } = await response.json()
  const off = addons.filter(addon => !addon.running).map(addon => addon.name)
  $('addons').textContent = off.length ? `Tiện ích chưa chạy: ${off.join(', ')}. Các phần cần chúng sẽ báo lỗi 503.` : 'Mọi tiện ích đang chạy.'
  for (const mark of document.querySelectorAll('[data-addon]')) {
    if (!off.includes(mark.dataset.addon)) continue
    mark.classList.add('off')
    mark.textContent += ', chưa chạy'
  }
}

async function start () {
  spec = await fetch('openapi.json').then(response => response.json())
  const operations = Object.entries(spec.paths).flatMap(([path, methods]) => Object.entries(methods).map(([method, operation]) => [path, method, operation]))
  $('operations').replaceChildren(...operations.map(operation => present(...operation)))
  $('contents').append(
    element('a', { href: '#conventions' }, 'Quy ước chung'),
    ...operations.map(([, , { operationId, summary }]) => element('a', { href: `#${operationId}` }, TEXTS[operationId]?.[0] ?? summary)),
    element('a', { href: '#problems' }, 'Mã lỗi'))
  $('codes').append(...Object.entries(spec['x-problem-codes']).map(([code, { status, description }]) =>
    element('tr', {}, element('td', {}, element('code', {}, code)), element('td', {}, String(status)), element('td', {}, english(description)))))
  // The browser looked for it before it was there.
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView()
  await showAddons()
}

start().catch(() => { $('operations').textContent = 'Không tải được openapi.json. Hãy tải lại trang.' })
