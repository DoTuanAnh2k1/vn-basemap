#!/usr/bin/env node
// Use the map page of a running map in a headless Chrome. See addons/tests/chrome.mjs for Chrome.
//
//   CHROME=/path/to/chrome node tests/check_page.mjs <address of the map> <image directory>
//
// Exits with 1 on failure.
import { check, finish, sleep, startChrome } from '../addons/tests/chrome.mjs'

const [address, images] = process.argv.slice(2)
if (!images) { console.error('Usage: check_page.mjs <address of the map> <image directory>'); process.exit(1) }

let chrome
const text = selector => chrome.run(`document.querySelector(${JSON.stringify(selector)})?.innerText ?? ''`)
const POPUP = '.maplibregl-popup-content'
const RESULTS = '#results li:not(.empty)'
const loaded = () => chrome.until('map.loaded() && map.areTilesLoaded()', 60)
const type = value => chrome.run(`(input => { input.value = ${JSON.stringify(value)}; input.dispatchEvent(new Event('input')) })(document.querySelector('#search input'))`)
const jump = async (lon, lat, zoom) => {
  await chrome.run(`map.jumpTo({ center: [${lon}, ${lat}], zoom: ${zoom} })`)
  await sleep(500)
  check(await loaded(), `tiles at ${lon}, ${lat}`)
}
/** Clicks and waits for a popup that was not there before: how long the lookup takes depends on the computer. */
const clickForPopup = async (x, y) => {
  await chrome.run(`document.querySelector('.maplibregl-popup-close-button')?.click()`)
  await chrome.click(x, y)
  await chrome.until(`document.querySelector('${POPUP}')`, 30)
}
const middle = async () => {
  const [x, y] = await chrome.run('(r => [r.width / 2, r.height / 2])(map.getContainer().getBoundingClientRect())')
  await clickForPopup(x, y)
}

try {
  chrome = await startChrome(images)
  await chrome.open(address)
  if (!await chrome.until('window.map?.isStyleLoaded()', 60)) throw new Error(`The page does not open. ${chrome.errors.join('\n')}`)
  check(await loaded(), 'tiles are there')
  await chrome.shot('page')

  // A point of the map says what it is. The first hospital, school... on the screen, wherever it is.
  await jump(105.8412, 21.0025, 17)
  // Labels come a moment after their tiles.
  let poi
  for (let i = 0; i < 60 && !poi; i++) {
    await sleep(500)
    poi = await chrome.run(`(() => {
      const layers = map.getStyle().layers.filter(l => l['source-layer'] === 'poi' && l.type === 'symbol').map(l => l.id)
      const f = map.queryRenderedFeatures([[400, 150], [1000, 700]], { layers }).find(f => f.properties.name)
      return f && { ...map.project(f.geometry.coordinates), name: f.properties['name:vi'] || f.properties.name }
    })()`)
  }
  check(poi, 'there is a place on the screen')
  if (poi) {
    await clickForPopup(poi.x, poi.y)
    const popup = await text(POPUP)
    check(popup.startsWith(poi.name), `a click on "${poi.name}" says: ${popup.replaceAll('\n', ' | ')}`)
    check(/Phường .*, Thành phố Hà Nội/.test(popup), 'with its commune')
    const report = await chrome.run(`document.querySelector('${POPUP} a')?.href`)
    const query = new URL(report).searchParams
    check(query.get('template') === 'wrong-place.yml' && query.get('place').includes(poi.name) && /^2\d\.\d+, 10\d\.\d+$/.test(query.get('location')), 'and a link to report it')
    await chrome.shot('page-place')
  }

  // Elsewhere, the commune. Hoang Sa and Truong Sa too.
  await jump(108.2, 16.03, 9)
  await jump(112.335, 16.95, 9)
  await middle()
  check((await text(POPUP)).includes('Đặc khu Hoàng Sa\nThành phố Đà Nẵng'), `Hoang Sa: ${(await text(POPUP)).replaceAll('\n', ' | ')}`)
  await jump(111.7, 8.9, 9)
  await middle()
  check((await text(POPUP)).includes('Đặc khu Trường Sa\nTỉnh Khánh Hòa'), `Truong Sa: ${(await text(POPUP)).replaceAll('\n', ' | ')}`)

  // Coordinates in the search box
  await type('10.7725, 106.698')
  check(await chrome.until(`document.querySelector('${RESULTS}')`, 5), 'coordinates are a result')
  await chrome.run(`document.querySelector('${RESULTS}').click()`)
  check(await chrome.until(`document.querySelector('${POPUP}')?.innerText.includes('Phường Bến Thành')`, 30), 'and say where that is')
  await sleep(4000)

  // Nearby
  check(await chrome.run('document.querySelectorAll("#kinds [data-kind]").length') >= 10, 'kinds of places')
  const visible = () => chrome.run('[...document.querySelectorAll("#kinds [data-kind]")].filter(b => b.checkVisibility()).length')
  check(await visible() === 3, 'three of them at first')
  await chrome.run('document.querySelector("#kinds .more").click()')
  check(await visible() >= 10, 'then all')
  await chrome.shot('page-kinds')
  await chrome.run('document.querySelector("#kinds [data-kind=health]").click()')
  check(await chrome.until(`document.querySelectorAll('${RESULTS}').length > 4`, 30), 'hospitals nearby')
  await sleep(1500)
  await loaded()
  const distances = (await chrome.run(`[...document.querySelectorAll('${RESULTS} small')].map(x => x.textContent)`)).map(d => {
    const [, n, unit] = d.match(/^([\d.,]+) (km|m) · /) || []
    return Number(n?.replace(',', '.')) * (unit === 'km' ? 1000 : 1)
  })
  check(distances.length > 4 && distances.every((d, i) => d >= (distances[i - 1] ?? 0) - 10), `the closest first: ${distances}`)
  await chrome.shot('page-nearby')
  await chrome.run(`document.querySelector('${RESULTS}').click()`)
  check(await chrome.until(`document.querySelector('${POPUP} strong')`, 30), `opens ${await text(`${POPUP} strong`)}`)
  await chrome.run('document.querySelector(".theme-button").click()')
  check(await chrome.until('map.getSource("nearby") && map.getLayer("nearby") && map.isStyleLoaded()', 30), 'the points survive the dark style')
  await loaded()
  await chrome.shot('page-nearby-dark')
  await chrome.run('document.querySelector("#kinds [data-kind=health]").click()')
  check(await chrome.run('document.querySelectorAll("#kinds [aria-pressed=true]").length') === 0, 'nearby is off again')

  // Measure
  await jump(106.7, 10.78, 13)
  await chrome.run('document.querySelector(".measure-button").click()')
  await chrome.click(500, 400)
  await chrome.click(700, 400)
  await chrome.click(700, 550)
  const shown = await text('#measure output')
  const expected = await chrome.run('(p => p[0].distanceTo(p[1]) + p[1].distanceTo(p[2]))([[500, 400], [700, 400], [700, 550]].map(x => map.unproject(x)))')
  check(Math.abs(parseFloat(shown.replace(',', '.')) * 1000 - expected) < 20, `measures ${shown}`)
  check(!await text(POPUP), 'without opening a place')
  await chrome.shot('page-measure')
  await chrome.key('Escape')
  check(await chrome.run('document.querySelector("#measure").hidden'), 'Escape ends it')

  // A phone
  await chrome.send('Emulation.setDeviceMetricsOverride', { width: 375, height: 700, deviceScaleFactor: 2, mobile: true })
  await sleep(1000)
  await chrome.run('document.querySelector("#kinds [data-kind=food]").click()')
  check(await chrome.until(`document.querySelectorAll('${RESULTS}').length > 4`, 30), 'nearby on a phone')
  check(await chrome.run('document.documentElement.scrollWidth <= 375'), 'nothing is wider than the phone')
  await sleep(2000)
  await chrome.shot('page-phone')
  check(!chrome.errors.length, `no script error ${chrome.errors.join('\n')}`)
} catch (error) {
  check(false, error.stack)
} finally {
  await chrome?.close()
}
finish()
