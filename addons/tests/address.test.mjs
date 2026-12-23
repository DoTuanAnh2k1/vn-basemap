// node --test addons/tests/address.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { countRows, describe, findPosition } from '../demo/www/address.mjs'

// Answers of addons/address/server.py.
const HCM = 'Thành phố Hồ Chí Minh'
const candidate = (commune, old = null, part = null, street = '', province = HCM) =>
  ({ commune, commune_code: '26740', province, province_code: '79', address: [street, commune, province].filter(Boolean).join(', '), part, old })
const answer = (status, candidates = [], note = '', street = '') => {
  const found = ['exact', 'already_new', 'geocoded'].includes(status) ? candidates[0] : {}
  return { query: 'x', status, address: found.address ?? null, commune: found.commune ?? null, province: found.province ?? null, street, candidates, note }
}
const DA_KAO = `Phường Đa Kao, Quận 1, ${HCM}`
const SPLIT = [candidate('Phường Tân Định', DA_KAO, 'một phần'), candidate('Phường Sài Gòn', DA_KAO, 'một phần')]

test('exact', () => {
  const shown = describe(answer('exact', [candidate('Phường Sài Gòn', `Phường Bến Nghé, Quận 1, ${HCM}`, 'toàn bộ', '12 Lê Lợi')], 'Đọc là Phường Bến Nghé.', '12 Lê Lợi'))
  assert.equal(shown.title, 'Địa chỉ mới')
  assert.equal(shown.found.address, `12 Lê Lợi, Phường Sài Gòn, ${HCM}`)
  assert.equal(shown.found.street, '12 Lê Lợi')
  assert.equal(shown.found.detail, `Từ Phường Bến Nghé, Quận 1, ${HCM}: toàn bộ`)
  assert.equal(shown.note, 'Đọc là Phường Bến Nghé.')
  assert.equal(shown.found.doubt, '')
  assert.deepEqual(shown.others, [])
})

test('ambiguous: every candidate, none as the answer', () => {
  const shown = describe(answer('ambiguous', SPLIT, 'Phường Đa Kao được chia cho 2 đơn vị.'))
  assert.equal(shown.found, null)
  assert.match(shown.title, /^Chưa rõ.*2 khả năng/)
  assert.deepEqual(shown.others.map(c => c.address), [`Phường Tân Định, ${HCM}`, `Phường Sài Gòn, ${HCM}`])
  assert.equal(shown.others[0].detail, `Từ ${DA_KAO}: một phần`)
  assert.ok(shown.others.every(c => /chưa chắc/.test(c.doubt)))
  assert.equal(shown.note, 'Phường Đa Kao được chia cho 2 đơn vị.')
})

test('ambiguous with an address by mistake is still not an answer', () => {
  const shown = describe({ ...answer('ambiguous', SPLIT), address: SPLIT[0].address })
  assert.deepEqual([shown.found, shown.others.length], [null, 2])
})

test('ambiguous with one candidate, when a part was not understood', () => {
  const shown = describe(answer('ambiguous', [candidate('Phường Sài Gòn')], 'Không nhận ra "Quận Xyz".'))
  assert.equal(shown.found, null)
  assert.match(shown.title, /^Chưa chắc chắn/)
  assert.equal(shown.others.length, 1)
})

test('geocoded: a guess that says so, and the other candidates', () => {
  const shown = describe(answer('geocoded', SPLIT, 'Chọn theo vị trí tuyến đường trên bản đồ.'))
  assert.match(shown.title, /kiểm lại/)
  assert.equal(shown.found.address, SPLIT[0].address)
  assert.match(shown.found.doubt, /kiểm lại/)
  assert.deepEqual(shown.others.map(c => c.address), [SPLIT[1].address])
})

test('already new, with older units of the same name', () => {
  const shown = describe(answer('already_new', [candidate('Phường Tân Định'), candidate('Phường Sài Gòn', DA_KAO)]))
  assert.equal(shown.title, 'Đây đã là địa chỉ mới')
  assert.equal(shown.found.detail, '')
  assert.match(shown.othersTitle, /địa chỉ cũ/)
  assert.equal(shown.others.length, 1)
})

test('not found', () => {
  const shown = describe(answer('not_found', [], 'Không nhận ra đơn vị hành chính.'))
  assert.match(shown.title, /^Không nhận ra/)
  assert.deepEqual([shown.found, shown.others], [null, []])
})

test('answers that cannot be used', () => {
  const bad = [
    null, [], {}, { status: 'exact', candidates: [] }, { status: 'constructor', candidates: [] },
    { status: 'ambiguous', candidates: null }, { status: 'ambiguous', candidates: [] }, { status: 'ambiguous', candidates: [{}] }
  ]
  for (const body of bad) assert.throws(() => describe(body), /không đọc được/, JSON.stringify(body))
})

// Results as findPlaces of app.mjs gives them.
const place = (text, lon = 106.7) => ({ text: `${text}, Việt Nam`, lon, lat: 10.77, box: [[lon, 10], [lon, 11]] })
const LE_LOI = { ...candidate('Phường Sài Gòn', null, null, '12 Lê Lợi'), street: '12 Lê Lợi' }
const unit = (commune, province) => ({ ...candidate(commune, null, null, '', province), street: '' })
const position = async (target, results) => {
  const asked = []
  const found = await findPosition(target, async query => { asked.push(query); return results })
  return { ...found, asked }
}

test('position of a house', async () => {
  const { place: p, precision, asked } = await position(LE_LOI, [place(`Lê Lợi, Phường Sài Gòn, ${HCM}`), place(`12, Đường Lê Lợi, Phường Sài Gòn, ${HCM}, 71000`, 106.71)])
  assert.deepEqual([p.lon, precision, asked], [106.71, 'house', [LE_LOI.address]])
})

test('position of the street only', async () => {
  assert.equal((await position(LE_LOI, [place(`15, Đường Lê Lợi, Phường Sài Gòn, ${HCM}`)])).precision, 'street')
  const asked = []
  const { precision } = await findPosition(LE_LOI, async query => { asked.push(query); return asked.length < 2 ? [] : [place(`Đường Lê Lợi, Phường Sài Gòn, ${HCM}`)] })
  assert.equal(precision, 'street')
  assert.deepEqual(asked, [LE_LOI.address, `Lê Lợi, Phường Sài Gòn, ${HCM}`]) // the offline search knows no house numbers
})

test('position of the commune only, told apart from a shop of the same name', async () => {
  const { place: p, precision } = await position(LE_LOI, [place(`Sài Gòn, Phường Sài Gòn, ${HCM}`), place(`12 Lê Lợi, Phường Bến Thành, ${HCM}`), place(`Phường Sài Gòn, ${HCM}`, 106.72)])
  assert.deepEqual([p.lon, precision], [106.72, 'commune'])
})

test('a commune that OpenStreetMap still has with its earlier type', async () => {
  assert.equal((await position(unit('Phường Long Thành', 'Thành phố Đồng Nai'), [place('Xã Long Thành, Tỉnh Đồng Nai')])).precision, 'commune')
})

test('position of Hoàng Sa and Trường Sa', async () => {
  for (const [name, province] of [['Hoàng Sa', 'Thành phố Đà Nẵng'], ['Trường Sa', 'Tỉnh Khánh Hòa']]) {
    for (const text of [`Đặc khu ${name}, ${province}`, `Quần đảo ${name}, Đặc khu ${name}, ${province}`]) {
      assert.equal((await position(unit(`Đặc khu ${name}`, province), [place(text)])).precision, 'commune', text)
    }
  }
})

test('no position rather than a wrong one', async () => {
  for (const text of [
    `Lê Lợi, Phường Bến Thành, ${HCM}`, // another commune
    'Phường Sài Gòn, Tỉnh Khánh Hòa', // another province
    `Chợ Sài Gòn, Phường Sài Gòn, ${HCM}`,
    `Phường Sai Gòn, ${HCM}`, // Xã Thạnh An and Xã Thanh An are both in this city
    `Đường Trần Lê Lợi, Phường Sài Gòn, ${HCM}`
  ]) assert.equal((await position(LE_LOI, [place(text)])).place, undefined, text)
})

const TAIL = ['trang_thai', 'dia_chi_moi', 'xa_moi', 'ma_xa', 'tinh_moi', 'ma_tinh', 'kha_nang', 'ghi_chu']
const csv = (rows, delimiter = ',') => rows.map(row => row.map(cell => /[",;\t\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell).join(delimiter) + '\r\n').join('')
const converted = (cells, status) => [...cells, status, '', '', '', '', '', '', 'a, "b"\nexact']

test('counting the rows of a converted file, wherever it is cut', () => {
  const rows = [['Tên, "họ"', 'Địa\nchỉ', ...TAIL], converted(['a', 'x\r\ny'], 'exact'), converted(['', '"'], 'ambiguous'), converted(['b', 'c', 'one cell more'], 'exact')]
  for (const delimiter of [',', ';', '\t']) {
    const text = csv(rows, delimiter)
    for (let size = 1; size <= text.length; size++) {
      const counter = countRows()
      for (let i = 0; i < text.length; i += size) counter.push(text.slice(i, i + size))
      assert.deepEqual(counter.end(), { columns: ['Tên, "họ"', 'Địa\nchỉ'], rows: 3, counts: { exact: 2, ambiguous: 1 } })
    }
  }
})

test('a converted file that is cut off, or something else', () => {
  const text = csv([['a', ...TAIL], converted(['x'], 'exact')])
  for (const bad of [text.slice(0, -1), text.slice(0, -30), '', '<h1>Bad gateway</h1>', 'a,b\r\n1,2\r\n']) {
    const counter = countRows()
    counter.push(bad)
    assert.throws(() => counter.end(), /không đọc được/, bad)
  }
  const counter = countRows()
  assert.throws(() => { for (let i = 0; i < 100; i++) counter.push('x'.repeat(65536)) }, /không đọc được/)
})
