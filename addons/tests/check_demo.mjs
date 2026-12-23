#!/usr/bin/env node
// Use the demo page in a headless Chrome, like a visitor would. See chrome.mjs for what it needs.
//
//   CHROME=/path/to/chrome node addons/tests/check_demo.mjs http://localhost:8090 <image directory> [services]
//
// services: which add-ons must be detected, for example "search,routing". Add "places" when the map has
// the offline search (files/vn-places.js), and "population" when it is loaded into gis. Exits with 1 on failure.
import { check, finish, sleep, startChrome } from './chrome.mjs'

const [url, images, services = ''] = process.argv.slice(2)
const expected = services.split(',').filter(Boolean)
let chrome

try {
  chrome = await startChrome(images)
  const { choose, click, convert, errors, open, pick, press, run, shot, status, until } = chrome
  /** Pictures only once everything is drawn: the machines of GitHub are slow at it. */
  const drawn = async name => {
    await sleep(500)
    check(await until('map.loaded() && !map.isMoving()', 90), `${name} drawn`)
  }
  // Around Da Nang, where roads exist on both sides of the clicks below.
  await open(`${url}/#11/16.03/108.18`)
  check(await until('document.body?.dataset.ready === "true"'), 'page is ready')

  const shown = name => run(`[...document.querySelectorAll('[data-needs=${name}]')].some(e => !e.hidden)`)
  for (const name of ['routing', 'tiles', 'terrain', 'address', 'imagery']) check(await shown(name) === expected.includes(name), `tools of ${name}: ${expected.includes(name) ? 'shown' : 'hidden'}`)

  await pick('LineString')
  await click(600, 300)
  await click(800, 400)
  check(/km$/.test(await status()), `distance: ${await status()}`)
  await press('finish')
  await pick('Polygon')
  await click(600, 500)
  await click(800, 500)
  await click(700, 650)
  check(/km²$/.test(await status()), `area: ${await status()}`)
  await press('finish')
  check(await run('document.querySelectorAll("#drawings li").length') === 2, 'two drawings kept')
  await shot('drawing')

  // Phu Lam, reference values of vn2000.test.mjs. The point is far from the meridian of Da Nang.
  await pick('info')
  const typeVn2000 = (x, y) => run(`document.getElementById('vn2000').open = true
    document.getElementById('vn2000-zone').value = '107.75,3'
    document.getElementById('vn2000-x').value = '${x}'
    document.getElementById('vn2000-y').value = '${y}'
    document.querySelector('#vn2000 button').click()`)
  await typeVn2000('989285,32', '1867548,55')
  check(await run('document.getElementById("vn2000-status").textContent.includes("ngoài Việt Nam")'), 'VN-2000 with X and Y swapped is refused')
  await typeVn2000('1.867.548,55', '989285.32')
  await sleep(4000)
  const popup = await run('document.querySelector(".maplibregl-popup-content")?.textContent') ?? ''
  check(popup.includes('16.834000, 112.339000') && popup.includes('X 1867548.55, Y 989285.32'), `VN-2000 of Phú Lâm: ${popup.replaceAll('\n', ' | ')}`)
  await shot('vn2000')
  await run(`document.getElementById('vn2000').open = false; document.getElementById('vn2000-zone').value = ''; location.hash = '#11/16.03/108.18'`)
  await sleep(1000)

  if (expected.includes('routing')) {
    await press('clear')
    await pick('route')
    await click(600, 400)
    await click(800, 600)
    check(await until('document.querySelectorAll("#steps li").length > 0', 20), `route: ${await status()}`)
    await drawn('route')
    await shot('route')
    await run(`location.hash = '#11/16.03/108.18'`)
    await sleep(1000)
    await pick('reach')
    await click(700, 400)
    check(await until('document.getElementById("status").textContent.startsWith("Vùng")', 20), `reach: ${await status()}`)
    await drawn('reach')
    // Without the data the page must not mention people at all.
    if (expected.includes('population')) await until('document.getElementById("status").textContent.includes("người")', 20)
    else await sleep(3000)
    check(/ người sinh sống ở đó \(ước tính 20\d\d\)/.test(await status()) === expected.includes('population'), `people there: ${await status()}`)
    await shot('reach')
    await pick('info')
  }
  if (expected.includes('search') || expected.includes('places')) {
    await pick('info')
    await run('document.getElementById("query").value = "Hoàng Sa"; document.querySelector("#search button").click()')
    check(await until('document.querySelectorAll("#results button").length > 0', 20), 'search has results')
    const first = await run('document.querySelector("#results button").textContent')
    // Not a street: many cities have one called Hoàng Sa.
    check(/^(Quần đảo|Đặc khu|Đảo) Hoàng Sa.*Việt Nam$/.test(first), `first result: ${first}`)
    await run('document.querySelector("#results button").click()')
    await drawn('search result')
    await shot('search')
  }
  if (expected.includes('address')) {
    const texts = selector => run(`[...document.querySelectorAll('${selector}')].map(e => e.textContent)`)
    const says = () => run('document.getElementById("address-status").textContent')
    for (const [address, title, found, others] of [
      ['Huyện Hoàng Sa, Đà Nẵng', 'Địa chỉ mới', 'Đặc khu Hoàng Sa, Thành phố Đà Nẵng', []],
      ['Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa', 'Địa chỉ mới', 'Đặc khu Trường Sa, Tỉnh Khánh Hòa', []],
      ['Phường Sài Gòn, TP.HCM', 'Đây đã là địa chỉ mới', 'Phường Sài Gòn, Thành phố Hồ Chí Minh', []],
      ['Phường Đa Kao, Quận 1, TP.HCM', 'Chưa rõ địa chỉ mới: có 2 khả năng', undefined, ['Phường Tân Định, Thành phố Hồ Chí Minh', 'Phường Sài Gòn, Thành phố Hồ Chí Minh']],
      ['Paris, France', 'Không nhận ra địa chỉ này', undefined, []]
    ]) {
      await convert(address)
      const shownNow = [await says(), (await texts('#address-answer .found span'))[0], await texts('#address-answer .candidate span')]
      check(JSON.stringify(shownNow) === JSON.stringify([title, found, others]), `${address}: ${shownNow.flat().filter(Boolean).join(' | ')}`)
      if (others.length) {
        check((await texts('#address-answer > p')).includes('Phường Đa Kao được chia cho 2 đơn vị.'), 'the note says why')
        await shot('address')
      }
    }
    for (const [address, unit] of expected.includes('search') || expected.includes('places') ? [['Huyện Hoàng Sa, Đà Nẵng', 'Đặc khu Hoàng Sa'], ['Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa', 'Đặc khu Trường Sa']] : []) {
      await convert(address)
      await run('document.querySelector("#address-answer .found button:last-of-type").click()')
      await until('document.querySelector(".maplibregl-popup-content")', 20)
      const told = await run('document.querySelector(".maplibregl-popup-content")?.textContent') ?? ''
      check(told.startsWith(unit) && told.includes(`Vị trí chung của ${unit}, không phải đúng địa chỉ`), `on the map: ${told.replaceAll('\n', ' | ')}`)
      await sleep(3000)
      await shot(`address-${unit.at(8) === 'H' ? 'hoang-sa' : 'truong-sa'}`)
    }

    await choose('address-file', 'khach-hang.csv', JSON.stringify('Khách hàng,Nơi ở\n"Nguyễn ""A"" B","Huyện Hoàng Sa, Đà Nẵng"\nB,"Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa"\nC,"Phường Đa Kao, Quận 1, TP.HCM"\nD,Paris\n'))
    check(await until('!document.getElementById("address-columns").hidden', 20), 'asks for the column of the addresses')
    check((await texts('#address-columns label')).join() === ' Khách hàng, Nơi ở', `columns: ${await texts('#address-columns label')}`)
    await run('document.querySelectorAll("#address-columns input")[1].click(); document.querySelector("#address-columns button").click()')
    check(await until('!document.getElementById("address-save").hidden', 20), `file: ${await run('document.getElementById("address-file-status").textContent')}`)
    const counts = await texts('#address-counts li')
    check(counts.length === 4 && /^2 .*\(exact\)/.test(counts[0]) && /^1 .*\(ambiguous\)/.test(counts[1]) && /^1 .*\(not_found\)/.test(counts[2]), `summary: ${counts.join(' | ')}`)
    const result = await run('fetch(document.getElementById("address-save").href).then(r => r.arrayBuffer()).then(b => new TextDecoder("utf-8", { ignoreBOM: true }).decode(b))')
    check(result.startsWith('\ufeffKhách hàng,Nơi ở,trang_thai,') && result.includes('\r\n"Nguyễn ""A"" B","Huyện Hoàng Sa, Đà Nẵng",exact,"Đặc khu Hoàng Sa, Thành phố Đà Nẵng"') &&
      result.includes(',exact,"Đặc khu Trường Sa, Tỉnh Khánh Hòa"') && result.trim().split('\r\n').length === 5, `download of ${result.length} characters`)
    check(await run('document.getElementById("address-save").download') === 'khach-hang-moi.csv', 'its name')
    await run('document.getElementById("address-list").scrollIntoView()')
    await shot('address-file')
    await run('document.getElementById("address").open = false')
  }
  for (const [service, layers] of [['tiles', ['boundaries']], ['terrain', ['hillshade', 'contours', 'relief']]]) {
    if (!expected.includes(service)) continue
    await run(`location.hash = '#9/16.03/107.9'`)
    for (const layer of layers) await run(`document.querySelector('[data-layer=${layer}]').click()`)
    await drawn(`layers of ${service}`)
    await shot(service)
  }
  if (expected.includes('imagery')) {
    // Hoang Sa, then An Bang, which has no picture.
    for (const [name, at] of [['hoang-sa', '#11/16.5/111.65'], ['an-bang', '#11/7.892/112.921']]) {
      await run(`location.hash = '${at}'`)
      for (const layer of ['satellite', 'landcover']) {
        await run(`document.querySelector('[data-layer=${layer}]').click()`)
        await sleep(4000)
        await shot(`imagery-${name}-${layer}`)
      }
      await click(900, 300, 2000)
      const told = await run('document.getElementById("landcover-status").textContent')
      check(/^Điểm vừa bấm/.test(told), `land cover near ${name}: ${told}`)
      for (const layer of ['satellite', 'landcover']) await run(`document.querySelector('[data-layer=${layer}]').click()`)
    }
  }
  check(!errors.length, `no script error ${errors.join('\n')}`)
} catch (error) {
  check(false, error.message)
} finally {
  await chrome?.close()
}
finish()
