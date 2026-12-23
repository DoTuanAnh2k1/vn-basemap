#!/usr/bin/env node
// Use the demo page in a headless Chrome, like a visitor would. See chrome.mjs for what it needs.
//
//   CHROME=/path/to/chrome node addons/tests/check_demo.mjs http://localhost:8090 <image directory> [services]
//
// services: which add-ons must be detected, for example "search,routing". Add "places" when the map has
// the offline search (files/vn-places.js). Exits with 1 on failure.
import { check, finish, sleep, startChrome } from './chrome.mjs'

const [url, images, services = ''] = process.argv.slice(2)
const expected = services.split(',').filter(Boolean)
let chrome

try {
  chrome = await startChrome(images)
  const { click, errors, open, pick, press, run, shot, status, until } = chrome
  // Around Da Nang, where roads exist on both sides of the clicks below.
  await open(`${url}/#11/16.03/108.18`)
  check(await until('document.body?.dataset.ready === "true"'), 'page is ready')

  const shown = name => run(`[...document.querySelectorAll('[data-needs=${name}]')].some(e => !e.hidden)`)
  for (const name of ['routing', 'tiles', 'terrain']) check(await shown(name) === expected.includes(name), `tools of ${name}: ${expected.includes(name) ? 'shown' : 'hidden'}`)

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
    await sleep(3000)
    await shot('route')
    await run(`location.hash = '#11/16.03/108.18'`)
    await sleep(1000)
    await pick('reach')
    await click(700, 400)
    check(await until('document.getElementById("status").textContent.startsWith("Vùng")', 20), `reach: ${await status()}`)
    await sleep(3000)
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
    await sleep(4000)
    await shot('search')
  }
  for (const [service, layers] of [['tiles', ['boundaries']], ['terrain', ['hillshade', 'contours', 'relief']]]) {
    if (!expected.includes(service)) continue
    await run(`location.hash = '#9/16.03/107.9'`)
    for (const layer of layers) await run(`document.querySelector('[data-layer=${layer}]').click()`)
    await sleep(6000)
    await shot(service)
  }
  check(!errors.length, `no script error ${errors.join('\n')}`)
} catch (error) {
  check(false, error.message)
} finally {
  await chrome?.close()
}
finish()
