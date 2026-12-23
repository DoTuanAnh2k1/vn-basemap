#!/usr/bin/env node
// Use the demo page where things go wrong: bad files, slow and broken services, a small screen.
// Runs on fake_services.mjs, so it needs no Docker and no data, only Chrome (see chrome.mjs) and MapLibre.
//
//   CHROME=/path/to/chrome node addons/tests/check_demo_faults.mjs <directory with maplibre-gl.js> <image directory>
import { check, finish, sleep, startChrome } from './chrome.mjs'
import { startServices } from './fake_services.mjs'

const [maplibre, images] = process.argv.slice(2)
const services = await startServices(maplibre, { offset: 20000 })
const { replace } = services
let chrome

try {
  chrome = await startChrome(images)
  const { click, errors, key, open, pick, press, run, send, shot, status, until } = chrome
  const count = selector => run(`document.querySelectorAll('${selector}').length`)
  const texts = selector => run(`[...document.querySelectorAll('${selector}')].map(e => e.textContent)`)
  const start = async hash => {
    for (const name of Object.keys(replace)) delete replace[name]
    await open('about:blank')
    await open(`${services.url}/${hash ?? '#11/16.03/108.18'}`)
    return until('document.body?.dataset.ready === "true"', 20)
  }
  const load = async (content, name = 'a.geojson') => {
    await run(`{
      const files = new DataTransfer()
      files.items.add(new File([${typeof content === 'string' ? JSON.stringify(content) : JSON.stringify(JSON.stringify(content))}], ${JSON.stringify(name)}))
      document.getElementById('file').files = files.files
      document.getElementById('file').dispatchEvent(new Event('change'))
    }`)
    await sleep(500)
  }
  const search = text => run(`document.getElementById('query').value = ${JSON.stringify(text)}; document.querySelector('#search button').click()`)
  const visible = text => run(`document.querySelector('.maplibregl-popup')?.textContent.includes(${JSON.stringify(text)}) ?? false`)
  const point = (coordinates, properties = {}) => ({ type: 'Feature', properties, geometry: { type: 'Point', coordinates } })
  const shape = (type, coordinates) => ({ type: 'Feature', properties: {}, geometry: { type, coordinates } })
  const square = (x, y, size) => [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]
  const HTML = '<img src=x onerror="window.hacked=1">'
  const place = (name, lon = 108.2, lat = 16.05) => ({ display_name: name, lat, lon, boundingbox: [lat - 0.01, lat + 0.01, lon - 0.01, lon + 0.01].map(String) })

  console.log('\n# Files')
  check(await start(), 'page is ready')
  await load({ type: 'FeatureCollection', features: [point([111.6, 16.53], { name: HTML }), { type: 'Feature', properties: null, geometry: null }, shape('LineString', [[108, 16], [108, 17]])] })
  check((await texts('#drawings li span')).join() === `${HTML}: 16.530000, 111.600000,111,2 km`, `import: ${await texts('#drawings li span')}`)
  check(await count('#drawings img') === 0, 'names in a file are text, not HTML')
  for (const [what, content] of [
    ['not JSON', 'lat,lon\n16,108'], ['empty file', ''], ['other JSON', { hello: 1 }], ['null', 'null'],
    ['no feature', { type: 'FeatureCollection', features: [] }],
    ['coordinates in metres', point([549000, 1780000])],
    ['a point without coordinates', point([])],
    ['a polygon without ring', { type: 'FeatureCollection', features: [point([108, 16]), shape('Polygon', [[]])] }],
    ['a line written as a point', { type: 'FeatureCollection', features: [point([108, 16]), shape('LineString', [108, 16])] }],
    ['text as coordinates', point(['108', '16'])],
    ['an unknown type', shape('Circle', [108, 16])]
  ]) {
    await load(content, 'bad.geojson')
    check(/^bad.geojson không phải/.test(await status()) && await count('#drawings li') === 2, `refused: ${what}`)
  }
  await load({ type: 'FeatureCollection', features: [point([108.2, 16.1]), point([])] }, 'good.geojson')
  check(await count('#drawings li') === 3 && /^Đã nhập 1 hình/.test(await status()), 'a good file still opens after the bad ones')

  await run(`URL.createObjectURL = blob => { window.exported = blob; return '#' }`)
  await press('export')
  const exported = await run('exported.text()')
  check(JSON.parse(exported).features.length === 3 && exported.includes('[111.6,16.53]'), 'export has every drawing')
  await run(`document.querySelectorAll('#drawings button')[1].click()`)
  check((await texts('#drawings li span')).length === 2 && !(await texts('#drawings li span')).includes('111,2 km'), 'delete removes that drawing only')
  await press('clear')
  check(await count('#drawings li') === 0 && await run(`document.getElementById('export').disabled && document.getElementById('clear').disabled`), 'delete all')
  await load(exported)
  check(await count('#drawings li') === 3, 'an exported file can be imported')
  await press('clear')

  await load({ type: 'FeatureCollection', features: [shape('Polygon', [square(108, 0, 1), square(108.25, 0.25, 0.5)]), shape('MultiPolygon', [[square(108, 5, 0.1)], [square(109, 5, 0.1)]]), shape('MultiLineString', [[[108, 16], [108, 17]], [[109, 16], [109, 17]]])] })
  const sizes = await texts('#drawings li span')
  const km2 = Number.parseFloat(sizes[0].replace('.', ''))
  check(Math.abs(km2 - 9273) < 30 && /km²$/.test(sizes[0]), `area without the hole: ${sizes[0]}`)
  check(/^24\d,.* km²$/.test(sizes[1]) && sizes[2] === '222,39 km', `size of the parts together: ${sizes.slice(1).join(' and ')}`)
  await press('clear')
  await run(`{
    const features = Array.from({ length: 200000 }, (_, i) => ({ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [105 + i / 1e5, 16] } }))
    const files = new DataTransfer()
    files.items.add(new File([JSON.stringify({ type: 'FeatureCollection', features })], 'big.geojson'))
    document.getElementById('file').files = files.files
    document.getElementById('file').dispatchEvent(new Event('change'))
  }`)
  check(await until(`document.getElementById('status').textContent.startsWith('Đã nhập 200000')`, 20), `200,000 shapes: ${await status()}`)
  check(/199\.950/.test((await texts('#drawings li')).at(-1)), `a long list says how much it leaves out: ${(await texts('#drawings li')).at(-1)}`)
  await press('clear')

  console.log('\n# Drawing')
  await start()
  await pick('LineString')
  await click(600, 300)
  await click(800, 400)
  await pick('Polygon')
  check(await run(`document.getElementById('finish').hidden`) && /^Bấm từng góc/.test(await status()), 'another mode drops the unfinished line')
  await click(600, 300)
  await click(800, 400)
  await key('Enter', '\r')
  check(await count('#drawings li') === 0, 'two corners are not an area')
  await click(700, 500)
  await key('Enter', '\r')
  check(await count('#drawings li') === 1, 'Enter finishes a drawing')
  await click(600, 300)
  await click(800, 400)
  await click(700, 500)
  await run(`document.getElementById('query').focus()`)
  await key('Enter', '\r')
  check(await count('#drawings li') === 1, 'Enter in the search box does not')
  await run(`document.querySelector('[name=mode]:checked').focus()`)
  await key('Escape')
  check(await run(`document.getElementById('finish').hidden`) && await count('#drawings li') === 1, 'Escape drops the unfinished drawing only')
  await pick('Point')
  await click(650, 450)
  check(await count('#drawings li') === 2, 'a point needs one click')

  console.log('\n# Search')
  await start()
  replace.search = () => ({ json: [place(HTML), place('Đường Trường Sa')] })
  await search('a')
  await until(`document.querySelectorAll('#results button').length`, 5)
  check((await texts('#results button'))[0] === HTML && await count('#results img') === 0, 'results are text, not HTML')
  await run(`document.querySelector('#results button').click()`)
  await sleep(300)
  check(await visible(HTML) && !await run('window.hacked'), 'so is the popup')
  replace.search = ({ searchParams }) => searchParams.get('q') === 'slow' ? { delay: 1500, json: [place('SLOW')] } : { json: [place('FAST')] }
  await search('slow')
  await search('fast')
  await sleep(2000)
  check((await texts('#results button')).join() === 'FAST', 'a slow answer does not replace a newer one')
  replace.search = ({ searchParams }) => searchParams.get('q') === 'slow' ? { delay: 1000, status: 500, json: { error: { code: 500, message: 'OLD' } } } : { json: [place('FAST')] }
  await search('slow')
  await search('fast')
  await sleep(1500)
  check(!await status(), `nor does a slow failure: ${await status()}`)
  replace.search = ({ pathname }) => pathname === '/search' ? { delay: 1000, json: [place('FOUND')] } : {}
  await search('a')
  await click(700, 400)
  await sleep(1500)
  check((await texts('#results button')).join() === 'FOUND' && !await status(), `a click on the map does not lose the search: ${await status()}`)
  for (const [what, answer] of [['an error', { status: 500, json: { error: { code: 500, message: 'Lỗi' } } }], ['HTML', { json: undefined, text: '<h1>Bad gateway</h1>' }], ['nothing', { hang: true }]]) {
    replace.search = () => answer
    await search('a')
    await sleep(600)
    const said = await status()
    check(/^Không tìm được: /.test(said) && !/[Ff]ailed|undefined|null|TypeError/.test(said) && await run(`document.getElementById('results').hidden`), `service answers ${what}: ${said}`)
  }
  replace.search = () => ({ json: [] })
  await search('a')
  await sleep(300)
  check(/^Không tìm thấy/.test(await status()), 'nothing found')

  console.log('\n# Position')
  await start()
  replace.search = ({ pathname }) => pathname === '/reverse' ? { delay: 1000, json: { display_name: 'LATE' } } : { json: [place('CHOSEN')] }
  await search('a')
  await sleep(300)
  await click(700, 400, 100)
  await run(`document.querySelector('#results button').click()`)
  await sleep(1500)
  check(await visible('CHOSEN'), 'a slow address does not replace a chosen result')
  await click(700, 400, 100)
  await pick('LineString')
  await sleep(1500)
  check(await count('.maplibregl-popup') === 0, 'nor comes back after changing the mode')
  replace.search = () => ({ status: 500, json: {} })
  await pick('info')
  await click(700, 400)
  check(await visible('16.'), 'coordinates are shown when the address fails')
  await search('16.534, 111.608')
  await sleep(500)
  check(await visible('16.534000, 111.608000'), 'coordinates typed in the search box')

  console.log('\n# Directions')
  await start()
  await pick('route')
  replace.routing = () => ({ delay: 1000 })
  await click(600, 400, 100)
  await click(800, 600, 100)
  await pick('info')
  await sleep(1500)
  check(!await status() && await run(`document.getElementById('steps').hidden`), 'a route found after changing the mode is dropped')
  await pick('route')
  await click(600, 400, 100)
  await click(800, 600, 100)
  await click(700, 500, 100)
  await sleep(1500)
  check(/^Bấm điểm đi/.test(await status()) && await run(`document.getElementById('steps').hidden`), `so is one overtaken by a new start: ${await status()}`)
  for (const [what, answer] of [
    ['too far', { status: 400, json: { error_code: 154, error: 'Path distance exceeds the max distance limit' } }],
    ['no road', { status: 400, json: { error_code: 171, error: 'No suitable edges near location' } }],
    ['no connection', { status: 400, json: { error_code: 442, error: 'No path could be found for input' } }],
    ['service gone', { hang: true }]
  ]) {
    for (const mode of ['route', 'reach']) {
      await pick('info')
      await pick(mode)
      replace.routing = () => answer
      await click(600, 400)
      if (mode === 'route') await click(800, 600)
      const said = await status()
      check(/^Không (tìm|tính) được/.test(said) && !/[Pp]ath|edges|[Ff]ailed/.test(said), `${mode}, ${what}: ${said}`)
    }
  }
  await start('#9/16.03/108.18')
  await pick('route')
  await click(350, 400)
  await click(1150, 420)
  await sleep(2000)
  await shot('route-wide')
  const [zoom, , longitude] = (await run('location.hash')).slice(1).split('/').map(Number)
  const world = z => 512 * 2 ** z / 360 // pixels per degree
  const left = 600 + (108.18 - 250 / world(9) - longitude) * world(zoom)
  check(left > 310, `the panel does not cover the start of a wide route, ${left.toFixed()} pixels from the left`)
  await start()
  await pick('route')
  replace.routing = () => ({ json: { trip: { summary: { length: 1, time: 60 }, legs: [{ shape: '_izlhA~rlgdF_{geC~ywl@', maneuvers: [{ instruction: HTML }, ...Array(60).fill({ instruction: 'Rẽ trái vào Đường Nguyễn Tất Thành.' })] }] } } })
  await click(600, 400)
  await click(800, 600)
  check((await texts('#steps li'))[0] === HTML && await count('#steps img') === 0, 'instructions are text, not HTML')
  await shot('route-long')
  check(!errors.length, `no script error ${errors.join('\n')}`)

  console.log('\n# Small screen')
  await send('Emulation.setDeviceMetricsOverride', { width: 375, height: 667, deviceScaleFactor: 2, mobile: true })
  await start()
  await shot('phone')
  for (const button of ['#search button', '.maplibregl-ctrl-zoom-in', '.maplibregl-ctrl-compass']) {
    check(await run(`(() => {
      const button = document.querySelector('${button}')
      const { left, right, top, bottom } = button.getBoundingClientRect()
      return [left + 3, right - 3].every(x => button.contains(document.elementFromPoint(x, (top + bottom) / 2)))
    })()`), `nothing covers ${button}`)
  }
  replace.search = () => ({ json: Array.from({ length: 8 }, (_, i) => place(i ? `Số ${i}, Đường Trường Sa, Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam` : 'X'.repeat(120))) })
  await search('a')
  await sleep(500)
  await shot('phone-results')
  check(await run(`document.documentElement.scrollWidth <= 375 && document.getElementById('panel').scrollWidth <= document.getElementById('panel').clientWidth`), 'nothing is wider than the screen')
  await run(`document.querySelectorAll('#results button')[7].scrollIntoView()`)
  check(await run(`(() => {
    const button = document.querySelectorAll('#results button')[7].getBoundingClientRect()
    return document.elementFromPoint(button.x + 20, button.y + button.height / 2)?.closest('#results') !== null
  })()`), 'the last result can be reached')
  await run(`document.querySelectorAll('#results button')[7].click()`)
  await sleep(4000)
  await shot('phone-chosen')
  check(await run(`(() => {
    const tip = document.querySelector('.maplibregl-popup-content').getBoundingClientRect()
    return tip.top >= document.getElementById('panel').getBoundingClientRect().bottom
  })()`), 'the panel does not cover the chosen place')

  console.log('\n# Services off')
  await send('Emulation.clearDeviceMetricsOverride')
  await open('about:blank')
  for (const name of ['search', 'routing', 'features', 'tiles', 'terrain']) replace[name] = () => ({ hang: true })
  await open(services.url)
  check(await until('document.body?.dataset.ready === "true"', 20), 'the page works without any add-on')
  check(await run(`[...document.querySelectorAll('[data-needs]')].every(e => e.hidden) && document.getElementById('layers').hidden`), 'and hides their tools')
  await search('Hoàng Sa')
  await sleep(300)
  check(/cần bật tiện ích/.test(await status()), `search by name: ${await status()}`)
  replace.map = ({ pathname }) => pathname !== '/files/vn-places.js' ? {} : {
    status: 200,
    text: `export class VnPlaces {
      async search (name) { return [{ name, lon: 112.05, lat: 16.35, commune: 'Đặc khu Hoàng Sa', province: 'Thành phố Đà Nẵng' }] }
      async locate () { return { commune: 'Đặc khu Hoàng Sa', province: 'Thành phố Đà Nẵng' } }
    }`
  }
  replace.routing = () => ({ delay: 60000 })
  await open('about:blank')
  await open(services.url)
  check(await until('document.body?.dataset.ready === "true"', 8), 'a service that never answers does not hold up the page')
  await search('Quần đảo Hoàng Sa')
  await sleep(300)
  check((await texts('#results button')).join() === 'Quần đảo Hoàng Sa, Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam', 'search that comes with the map')
  await click(700, 400)
  check(await visible('Đặc khu Hoàng Sa, Thành phố Đà Nẵng, Việt Nam'), 'and its addresses')
  replace.map = () => ({ hang: true })
  await open('about:blank')
  await open(services.url)
  check(await until(`document.getElementById('status')?.textContent.startsWith('Không mở được bản đồ')`, 10), 'says so when the map is off')
  check(!errors.length, `no script error ${errors.join('\n')}`)
} catch (error) {
  check(false, error.stack)
} finally {
  await chrome?.close()
  services.close()
}
finish()
