// Runs web/files/vn-places.js on freshly built data:  node tests/check_places.mjs <files-dir>
import { readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const dir = resolve(process.argv[2])
const { VnPlaces } = await import(pathToFileURL(resolve('web/files/vn-places.js')))
const places = new VnPlaces('', async url => JSON.parse(await readFile(join(dir, url), 'utf8')))
let failed = 0
function check (ok, what, got) {
  if (!ok) failed++
  console.log(ok ? 'ok  ' : 'FAIL', what, ok ? '' : JSON.stringify(got))
}

// [query, name expected among the first n results, n]
for (const [query, name, n] of [
  ['Đà Nẵng', 'Thành phố Đà Nẵng', 1],
  ['da nang', 'Thành phố Đà Nẵng', 1],
  ['khanh ho', 'Tỉnh Khánh Hòa', 1],
  ['hoang sa', 'Quần đảo Hoàng Sa', 2],
  ['truong sa', 'Quần đảo Trường Sa', 2],
  ['dac khu hoang sa', 'Đặc khu Hoàng Sa', 1],
  ['đảo song tử tây', 'Đảo Song Tử Tây', 1],
  ['phuong ben thanh', 'Phường Bến Thành', 1],
  ['ho hoan kiem', 'Hồ Hoàn Kiếm', 3],
  ['sân bay nội bài', 'Sân bay Quốc tế Nội Bài', 5],
  // Abbreviations: OSM has the full name of some places and the abbreviation of others.
  ['THPT Quang Trung - Đống Đa', 'Trường Trung học phổ thông Quang Trung - Đống Đa', 1],
  ['thpt quang trung dong da', 'Trường Trung học phổ thông Quang Trung - Đống Đa', 1],
  ['Quang Trung Đống Đa', 'Trường Trung học phổ thông Quang Trung - Đống Đa', 1],
  ['THPT Kim Liên', 'Trường Trung học phổ thông Kim Liên', 1],
  ['BV Bạch Mai', 'Bệnh viện Bạch Mai', 1],
  ['ĐH Bách khoa Hà Nội', 'Đại học Bách khoa Hà Nội', 1],
  ['tp da nang', 'Thành phố Đà Nẵng', 1],
  ['Ủy ban nhân dân phường Đống Đa', 'Đảng ủy - HĐND - UBND phường Đống Đa', 3],
  // From build/extra-places.tsv
  ['THPT Than Uyên', 'Trường Trung học phổ thông Than Uyên', 1],
  ['THPT Mường Kim', 'Trung học phổ thông Mường Kim', 1],
  ['UBND xã Pha Mu', 'Ủy ban nhân dân xã Pha Mu (cũ)', 1],
  ['THCS Ngọc Chấn', 'Trường Trung học cơ sở Ngọc Chấn', 1],
  ['khach san co to van chay', 'Khách sạn Cô Tô Vàn Chảy', 1],
  ['Bảo tàng Gấu Teddy Phú Quốc', 'Bảo tàng Gấu Teddy Phú Quốc', 1]
]) {
  const found = await places.search(query)
  check(found.slice(0, n).some(p => p.name === name), `search "${query}" -> ${name}`, found.map(p => p.name))
}
const streets = await places.search('nguyen hue ho chi minh')
check(streets.slice(0, 3).some(p => /Nguyễn Huệ$/.test(p.name) && p.province === 'Thành phố Hồ Chí Minh'),
  'street with its province', streets)
check((await places.search('zzqx')).length === 0, 'nonsense finds nothing')

for (const [what, lon, lat, commune, province] of [
  ['Hoan Kiem lake', 105.8524, 21.0288, 'Phường Hoàn Kiếm', 'Thành phố Hà Nội'],
  ['Ben Thanh market', 106.698, 10.7725, 'Phường Bến Thành', 'Thành phố Hồ Chí Minh'],
  ['Phu Lam island', 112.335, 16.835, 'Đặc khu Hoàng Sa', 'Thành phố Đà Nẵng'],
  ['Truong Sa island', 111.92, 8.645, 'Đặc khu Trường Sa', 'Tỉnh Khánh Hòa']
]) {
  const r = await places.locate(lon, lat)
  check(r?.commune === commune && r?.province === province, `locate ${what} -> ${commune}, ${province}`,
    r && [r.commune, r.province])
}
check(await places.locate(102.6, 17.96) === null, 'Vientiane is outside')

// Places by kind
for (const { id } of await places.kinds()) {
  const found = await places.nearby(id, [105.8524, 21.0288])
  check(found.length && found.every((p, i) => p.distance >= (found[i - 1]?.distance ?? 0)), `nearby ${id} in Hanoi: ${found.length}`)
}
const fuel = await places.nearby('fuel', [103.4558, 22.3964], { radius: 50000 })
check(fuel.length > 2, 'fuel around Lai Chau', fuel)
check((await places.nearby('health', [106.698, 10.7725]))[0].distance < 1500, 'a hospital near Ben Thanh')

// House numbers: some of those in the files are found again
const { houses } = await places.load('search/index.json')
let count = 0
for (let i = 0; i < houses; i++) {
  const streets = Object.values(await places.load(`house/${i}.json`)).flat()
  count += streets.reduce((n, [, , list]) => n + list.length, 0)
  if (i % 16) continue
  const [street, , [[number, lon, lat]]] = streets.find(([s, , list]) => /^(Đường |Phố )?\p{L}+ \p{L}+$/u.test(s) && /^\d+$/.test(list[0][0]))
  const found = await places.search(`${number} ${street}`, { near: [lon, lat] })
  check(found[0]?.type === 'Số nhà' && found[0].name.startsWith(`${number} `) && Math.hypot(found[0].lon - lon, found[0].lat - lat) < 0.05,
    `search "${number} ${street}"`, found)
}
check(count > 30000, `house numbers: ${count}`)

// Administrative units
const index = await places.load('search/index.json')
check(new Set(index.admin.map(a => a[1])).size === 34, '34 provinces')
check(index.admin.length > 3200, 'communes', index.admin.length)
console.log(failed ? `\n${failed} CHECKS FAILED` : '\nALL CHECKS PASSED')
process.exit(failed ? 1 : 0)
