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
  const { choose, click, convert, errors, key, open, pick, press, run, send, shot, status, until } = chrome
  const count = selector => run(`document.querySelectorAll('${selector}').length`)
  const texts = selector => run(`[...document.querySelectorAll('${selector}')].map(e => e.textContent)`)
  const start = async hash => {
    for (const name of Object.keys(replace)) delete replace[name]
    await open('about:blank')
    await open(`${services.url}/${hash ?? '#11/16.03/108.18'}`)
    return until('document.body?.dataset.ready === "true"', 20)
  }
  const load = async (content, name = 'a.geojson') => {
    await choose('file', name, JSON.stringify(typeof content === 'string' ? content : JSON.stringify(content)))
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

  const population = answer => ({ pathname }) => pathname === '/functions/population/items.json' ? answer : null
  await start('#9/16.5/112')
  await pick('reach')
  await click(700, 400)
  await until(`document.getElementById('status').textContent.includes('.')`, 5)
  check(/phút\. Không có dữ liệu dân số .*Hoàng Sa.*Việt Nam/.test(await status()) && !/[0-9] người|Dưới/.test(await status()), `Hoàng Sa has no data, not zero people: ${await status()}`)
  await shot('population-hoang-sa')
  await start()
  await pick('reach')
  replace.features = population({ status: 500, text: 'Error' })
  await click(700, 400)
  await until(`document.getElementById('status').textContent.includes('.')`, 5)
  check(await status() === 'Vùng đi tới được trong 20 phút. Không tính được số người sinh sống', `population broken: ${await status()}`)
  replace.features = population({ delay: 1500 })
  await click(720, 400)
  await sleep(500)
  check(await status() === 'Vùng đi tới được trong 20 phút', `the area does not wait for its population: ${await status()}`)
  await pick('info')
  await sleep(2000)
  check(!await status(), 'a late population is dropped')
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

  console.log('\n# Addresses')
  await start()
  const says = () => run(`document.getElementById('address-status').textContent`)
  const fileSays = () => run(`document.getElementById('address-file-status').textContent`)
  const popup = () => run(`document.querySelector('.maplibregl-popup-content')?.textContent ?? ''`)
  const candidate = (commune, street = '', old = null, part = null) => ({ commune, province: 'Tỉnh Khánh Hòa', address: [street, commune, 'Tỉnh Khánh Hòa'].filter(Boolean).join(', '), old, part })
  const answer = (status, candidates, { note = '', street = '' } = {}) => ({ json: { status, street, note, candidates, address: ['ambiguous', 'not_found'].includes(status) ? null : candidates[0].address } })
  const only = json => ({ pathname }) => pathname === '/health' ? {} : json
  const see = async (number = 0) => {
    await run(`document.querySelectorAll('#address-answer .place')[${number}].querySelector('button:last-of-type').click()`)
    await sleep(600)
  }
  await run(`document.getElementById('address').open = true`)
  check(await run(`document.getElementById('address-host').textContent`) === 'localhost:28086', 'names the server that gets the file')
  replace.address = only(answer('ambiguous', [candidate('Phường Nha Trang', HTML, HTML), candidate('Phường Bắc Nha Trang')], { note: HTML, street: HTML }))
  await convert('a')
  check((await texts('#address-answer .candidate span'))[0].startsWith(HTML) && (await texts('#address-answer > p')).includes(HTML) && await count('#address-answer img') === 0, 'answers are text, not HTML')
  check(await count('#address-answer .found') === 0 && await count('#address-answer .candidate') === 2, 'candidates, and none as the answer')
  replace.search = () => ({ json: [place('Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)] })
  await see()
  check((await popup()).includes(HTML) && /chưa chắc là địa chỉ đúng/.test(await popup()) && !await run('window.hacked'), 'so is the popup, which says that it is one of several')
  replace.address = only(answer('geocoded', [candidate('Phường Nha Trang', '5 Lê Lợi'), candidate('Phường Bắc Nha Trang', '5 Lê Lợi')], { street: '5 Lê Lợi' }))
  await convert('a')
  check(/cần kiểm lại/.test(await says()) && await count('#address-answer .found') === 1 && await count('#address-answer .candidate') === 1, `a guess by the map: ${await says()}`)
  for (const [what, results, told] of [
    ['the house', [place('5, Đường Lê Lợi, Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)], /Vị trí số nhà.*kiểm lại/],
    ['the street', [place('Đường Lê Lợi, Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)], /Chỉ tìm được tuyến đường/],
    ['the commune', [place('Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)], /Vị trí chung của Phường Nha Trang, không phải đúng địa chỉ/]
  ]) {
    replace.search = () => ({ json: results })
    await see()
    check(told.test(await popup()) && /cần kiểm lại/.test(await popup()), `position of ${what}: ${(await popup()).replaceAll('\n', ' | ')}`)
  }
  for (const [what, reply, told] of [
    ['somewhere else', { json: [place('Đường Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh, Việt Nam')] }, /^Không tìm thấy vị trí/],
    ['nothing', { json: [] }, /^Không tìm thấy vị trí/],
    ['an error', { status: 500, json: { error: { code: 500, message: 'Lỗi' } } }, /^Không tìm được vị trí: Lỗi/]
  ]) {
    replace.search = () => reply
    await see()
    const said = (await texts('#address-answer .found [role=status]'))[0]
    check(told.test(said) && !await popup(), `search finds ${what}: ${said}`)
  }
  replace.search = ({ pathname }) => pathname === '/search' ? { delay: 500, json: [place('Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)] } : {}
  await see()
  await click(700, 400, 1500)
  check(/\d\.\d{6}, 1\d\d\./.test(await popup()) && !/Vị trí/.test(await popup()) && (await texts('#address-answer .found [role=status]'))[0] === '', 'a slow position does not replace a click on the map')

  replace.address = ({ pathname, searchParams }) => pathname === '/health' ? {} : { delay: searchParams.get('q') === 'slow' ? 1000 : 0, ...answer('exact', [candidate(searchParams.get('q'))]) }
  await convert('slow', false)
  await convert('fast')
  await sleep(1500)
  check((await texts('#address-answer .found span')).join() === 'fast, Tỉnh Khánh Hòa', 'a slow answer does not replace a newer one')
  await run(`document.getElementById('address-query').value = 'số 1,\\nTrường Sa'; document.getElementById('address-query').focus()`)
  await key('Enter', '\r')
  await sleep(300)
  check((await texts('#address-answer .found span')).join() === 'số 1,, Trường Sa, Tỉnh Khánh Hòa', 'Enter converts, and lines are kept apart')
  await run(`navigator.clipboard.writeText = async text => { window.copied = text }`)
  await run(`document.querySelector('#address-answer .found button').click()`)
  await sleep(100)
  check(await run('window.copied') === 'số 1,, Trường Sa, Tỉnh Khánh Hòa' && (await texts('#address-answer .found button'))[0] === 'Đã chép', 'copy')
  await run(`Object.defineProperty(navigator, 'clipboard', { value: undefined }); document.addEventListener('copy', () => { window.copied = document.activeElement.value })`)
  await run(`window.copied = ''; document.querySelector('#address-answer .found button').click()`)
  await sleep(100)
  check(await run('window.copied') === 'số 1,, Trường Sa, Tỉnh Khánh Hòa', 'copy without a clipboard, as on plain http')
  for (const [what, reply] of [
    ['an error', { status: 400, json: { error: 'Tham số q là một địa chỉ.' } }], ['HTML', { json: undefined, text: '<h1>Bad gateway</h1>' }],
    ['another JSON', { json: {} }], ['nothing', { hang: true }]
  ]) {
    replace.address = only(reply)
    await convert('a')
    check(/^Không đổi được: /.test(await says()) && !/[Ff]ailed|undefined|null|TypeError/.test(await says()) && await count('#address-answer *') === 0, `the add-on answers ${what}: ${await says()}`)
  }

  delete replace.address
  const settled = () => until(`!/^Đang/.test(document.getElementById('address-file-status').textContent)`, 60)
  const offered = () => run(`document.getElementById('address-save').hidden === false`)
  await choose('address-file', 'a.csv', JSON.stringify(`"${HTML.replaceAll('"', '""')}","Số, đường",Tỉnh,Tỉnh,\nx,Huyện Hoàng Sa,Đà Nẵng,x,x\n`))
  await settled()
  check((await texts('#address-columns label')).join('|') === ` ${HTML}| Số, đường| Tỉnh (cột đầu tiên có tên này)` && await count('#address-columns img') === 0, `columns are text, not HTML: ${(await texts('#address-columns label')).join('|')}`)
  check(await run(`document.querySelector('#address-columns button').disabled`), 'no conversion without a column')
  await run(`for (const i of [2, 1, 2, 2, 1, 1]) document.querySelectorAll('#address-columns input')[i].click()`)
  check((await texts('#address-columns p')).join() === 'Ghép theo thứ tự: Tỉnh, Số, đường', `several columns in the order of the clicks: ${await texts('#address-columns p')}`)
  await run(`for (const i of [2, 2]) document.querySelectorAll('#address-columns input')[i].click(); document.querySelector('#address-columns button').click()`)
  await settled()
  check((await texts('#address-counts li')).join() === '1 Đổi được (exact)' && await offered(), `their address is joined: ${await texts('#address-counts li')}`)
  await press('address-again')
  check((await texts('#address-columns label')).length === 3 && !await offered(), 'another column can be chosen afterwards')
  for (const [what, name, content, told] of [['empty', 'trong.csv', '', /File trống/], ['a header only', 'dau.csv', 'Địa chỉ\n', /chỉ có dòng tiêu đề/]]) {
    await choose('address-file', name, JSON.stringify(content))
    await settled()
    check(told.test(await fileSays()) && !await offered() && await run(`document.getElementById('address-columns').hidden`), `${what} file: ${await fileSays()}`)
  }
  for (const [what, reply, told] of [
    ['a file that is too large', { status: 413, text: undefined, json: { error: 'File quá 100 MB.' } }, /: File quá 100 MB\.$/], ['HTML', { status: 502, text: '<h1>Bad gateway</h1>' }, /HTTP 502$/],
    ['something else', { text: '<h1>Hello</h1>' }, /: kết quả không đọc được$/], ['nothing', { hang: true }, /^Không gửi được a.csv/], ['half of the result', { text: 'Địa chỉ,trang_thai,dia_chi_moi,xa_moi,ma_xa,tinh_moi,ma_tinh,kha_nang,ghi_chu\r\nx,exact,,,,,,,\r\ny,ex', cut: true }, /^Kết quả của a.csv bị đứt/]
  ]) {
    replace.address = only(reply)
    await choose('address-file', 'a.csv', JSON.stringify('Địa chỉ\nx\n'))
    await settled()
    check(told.test(await fileSays()) && !await offered() && await run(`document.getElementById('address-stop').hidden`), `the add-on answers ${what}: ${await fileSays()}`)
  }
  replace.address = ({ body }) => ({ delay: body.includes('slow') ? 1000 : 0 })
  await choose('address-file', 'slow.csv', JSON.stringify('Địa chỉ\nslow\n'))
  await sleep(200)
  await choose('address-file', 'fast.csv', JSON.stringify('Địa chỉ\nx\ny\n'))
  await sleep(1500)
  check(await fileSays() === 'Xong 2 dòng của fast.csv.', `a slow file does not replace a newer one: ${await fileSays()}`)
  await choose('address-file', 'slow.csv', JSON.stringify('Địa chỉ\nslow\n'))
  await sleep(200)
  await press('address-stop')
  await sleep(1500)
  check(await fileSays() === 'Đã dừng đổi slow.csv.' && !await offered(), `stop: ${await fileSays()}`)
  const big = 'Địa chỉ,trang_thai,dia_chi_moi,xa_moi,ma_xa,tinh_moi,ma_tinh,kha_nang,ghi_chu\r\n' + '"Huyện Hoàng Sa, Đà Nẵng",exact,"Đặc khu Hoàng Sa, Thành phố Đà Nẵng",Đặc khu Hoàng Sa,20333,Thành phố Đà Nẵng,48,,\r\n'.repeat(500000)
  replace.address = only({ text: big })
  await run(`window.longest = 0; window.last = performance.now(); setInterval(() => { const now = performance.now(); longest = Math.max(longest, now - last); last = now }, 10)`)
  await choose('address-file', 'big.csv', `'Địa chỉ\\n' + '"Huyện Hoàng Sa, Đà Nẵng"\\n'.repeat(500000)`)
  await run('window.longest = 0') // building the file above is not the page's work
  await settled()
  check((await texts('#address-counts li')).join() === '500.000 Đổi được (exact)', `500,000 rows, ${(big.length / 1e6).toFixed()} million characters: ${await fileSays()}`)
  check(await run('longest') < 500, `the page never stops for long: ${Math.round(await run('longest'))} ms`)
  check(await run(`fetch(document.getElementById('address-save').href).then(r => r.blob()).then(b => b.size)`) === Buffer.byteLength(big), 'the download is complete')
  check(!errors.length, `no script error ${errors.join('\n')}`)

  console.log('\n# Imagery')
  await start()
  const layer = name => run(`document.querySelector('[data-layer=${name}]').click()`)
  const cover = () => run(`document.getElementById('landcover-status').textContent`)
  const shares = () => texts('#landcover-classes li').then(all => all.filter(text => text.includes('%')))
  /** The colour on the screen, as "red,green,blue". */
  const pixel = async (x, y) => run(`fetch('data:image/png;base64,${(await send('Page.captureScreenshot')).data}').then(r => r.blob()).then(createImageBitmap).then(picture => {
    const context = new OffscreenCanvas(1, 1).getContext('2d')
    context.drawImage(picture, ${-x}, ${-y})
    return context.getImageData(0, 0, 1, 1).data.slice(0, 3).join()
  })`)
  const turnsTo = async (x, y, ...colours) => {
    for (let i = 0; i < 20 && !colours.includes(await pixel(x, y)); i++) await sleep(250)
    return colours.includes(await pixel(x, y))
  }
  const classes = ['0,100,0', '240,150,255']
  await layer('landcover')
  check(await turnsTo(900, 300, ...classes), `land cover in the colours of its classes: ${await pixel(900, 300)}`)
  check(await count('#landcover-classes li') === 11 && !await run(`document.getElementById('landcover').hidden`), 'legend of 11 classes')
  check((await texts('#landcover small'))[0].includes('© ESA WorldCover project 2021'), 'credit')
  await layer('satellite')
  await sleep(1000)
  check(await turnsTo(900, 300, ...classes), 'the satellite goes below the land cover, although it was switched on later')
  await click(900, 300)
  check(/^Điểm vừa bấm: (Cây thân gỗ|Đất trồng cây hằng năm)$/.test(await cover()), `class of a point: ${await cover()}`)
  await pick('Polygon')
  for (const [x, y] of [[500, 200], [1100, 200], [1100, 700], [500, 700]]) await click(x, y)
  await press('finish')
  await until(`document.getElementById('landcover-status').textContent.startsWith('Tỉ lệ')`, 10)
  const halves = (await shares()).map(text => Number(text.match(/([\d,]+)%$/)[1].replace(',', '.')))
  check(halves.length === 2 && halves.every(share => share > 35 && share < 65) && Math.abs(halves[0] + halves[1] - 100) < 0.2, `shares in an area: ${await shares()}`)
  check(!classes.includes(await pixel(700, 600)), 'drawings stay above the pictures')
  await shot('imagery')
  replace.imagery = () => ({ status: 500 })
  await run(`location.hash = '#11/12.03/108.18'`)
  await sleep(500)
  await pick('info')
  await click(900, 300)
  check(await until(`document.getElementById('landcover-status').textContent.startsWith('Không đọc được')`, 5) && !(await shares()).length, `broken: ${await cover()}`)
  delete replace.imagery
  await start('#11/7.892/112.921')
  const sea = await pixel(900, 300)
  await layer('landcover')
  await layer('satellite')
  await sleep(1500)
  check(await pixel(900, 300) === sea, `transparent without a picture: ${await pixel(900, 300)}`)
  await click(900, 300)
  check(await cover() === 'Điểm vừa bấm không có dữ liệu lớp phủ.', 'and says so')
  await layer('landcover')
  check(await run(`document.getElementById('landcover').hidden`), 'the legend goes away with the layer')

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

  await start()
  await run(`document.getElementById('address').open = true; document.getElementById('address').scrollIntoView()`)
  await shot('phone-address')
  replace.address = only(answer('ambiguous', ['X'.repeat(80), 'Phường Bắc Nha Trang', 'Phường Nha Trang'].map(name => candidate(name, 'Căn hộ 1203, Tòa nhà Hoa Sen, 25/3 Đường Trần Phú', 'Phường Vĩnh Nguyên, Thành phố Nha Trang, Tỉnh Khánh Hòa', 'một phần')), { street: 'Căn hộ 1203, Tòa nhà Hoa Sen, 25/3 Đường Trần Phú', note: 'Phường Vĩnh Nguyên được chia cho 3 đơn vị.' }))
  await convert('a')
  await shot('phone-address-answer')
  replace.search = () => ({ json: [place('Đường Trần Phú, Phường Nha Trang, Tỉnh Khánh Hòa, Việt Nam', 109.19, 12.24)] })
  await see(2)
  await sleep(4000)
  await shot('phone-address-map')
  check(await run(`(() => {
    const tip = document.querySelector('.maplibregl-popup-content').getBoundingClientRect()
    return tip.top >= document.getElementById('panel').getBoundingClientRect().bottom && tip.left >= 0 && tip.right <= 375
  })()`), 'the panel does not cover the converted address on the map')
  delete replace.address
  await choose('address-file', 'mot-ten-file-that-dai-de-xem-co-vo-khung-hay-khong-2026.csv', JSON.stringify(`${'Cột'.repeat(40)},${Array.from({ length: 30 }, (_, i) => `Cột ${i}`)}\n${',x'.repeat(30)}\n`))
  await settled()
  await run(`document.getElementById('address-list').scrollIntoView()`)
  await shot('phone-address-columns')
  await run(`document.querySelectorAll('#address-columns input')[1].click(); document.querySelector('#address-columns button').click()`)
  await settled()
  await run(`document.getElementById('address-list').scrollIntoView()`)
  await shot('phone-address-file')
  check(await offered() && await run(`document.documentElement.scrollWidth <= 375 && document.getElementById('panel').scrollWidth <= document.getElementById('panel').clientWidth`), 'nothing of it is wider than the screen')

  console.log('\n# Services off')
  await send('Emulation.clearDeviceMetricsOverride')
  await open('about:blank')
  for (const name of ['search', 'routing', 'features', 'tiles', 'terrain', 'address', 'imagery']) replace[name] = () => ({ hang: true })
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
  delete replace.address
  await open('about:blank')
  await open(services.url)
  check(await until('document.body?.dataset.ready === "true"', 8), 'only the address add-on')
  await convert('Huyện Hoàng Sa, Đà Nẵng')
  await see()
  check((await popup()).includes('Vị trí chung của Đặc khu Hoàng Sa'), `position by the search that comes with the map: ${(await popup()).replaceAll('\n', ' | ')}`)
  delete replace.map
  await open('about:blank')
  await open(services.url)
  await until('document.body?.dataset.ready === "true"', 8)
  await convert('Huyện Hoàng Sa, Đà Nẵng')
  check((await texts('#address-answer .found button')).join() === 'Chép', 'no map button without any search')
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
