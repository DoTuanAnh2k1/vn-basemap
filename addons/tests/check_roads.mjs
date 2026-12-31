import { startChrome, check, finish } from './chrome.mjs'
const page = await startChrome(process.argv[3] || 'images/roads', 1360, 850)
try {
  await page.open(process.argv[2] || 'http://127.0.0.1:8093/')
  if (!await page.until('document.readyState === "complete" && !!document.querySelector("#sample")', 10)) throw Error('Page missing')
  await page.press('sample')
  check(await page.until('document.querySelectorAll("#results button").length === 11', 5), 'load sample layers')
  await page.run('document.querySelector("#results button").click()')
  check(await page.run('!document.querySelector("#editor").hidden'), 'open sign editor')
  await page.run('document.querySelector("#note").value = "Test note"')
  await page.press('save')
  await page.run('document.querySelector("#results button").click()')
  check(await page.run('document.querySelector("#note").value === "Test note"'), 'save notes')
  await page.press('close')
  await page.run('document.querySelector("#step").value = 2; document.querySelector("#step").dispatchEvent(new Event("input"))')
  check(await page.run('document.querySelector("#alert").textContent.length > 5'), 'display simulated alert')
  await page.shot('sample')
  await page.press('live')
  check(await page.run('document.querySelector("#gps-status").textContent.includes("dữ liệu mẫu")'), 'refuse GPS on sample')
  await page.press('dashboard')
  check(await page.until('document.querySelector("#library").open && !document.querySelector("#library").inert', 5), 'dashboard opens')
  check(await page.run('document.querySelector("#stats b").textContent === "11"'), 'count all rows')
  if (process.argv.includes('--database')) {
    const key = 'test-' + Date.now()
    await page.run('document.getElementById("dataset").value = ' + JSON.stringify(key))
    await page.press('persist')
    check(await page.until('document.querySelectorAll("#history button").length === 1 && !document.querySelector("#library").inert', 5), 'save dataset')
    await page.press('persist')
    check(await page.until('document.querySelectorAll("#history button").length === 2 && !document.querySelector("#library").inert', 5), 'append version')
    await page.run('document.querySelector("#history button:last-child").click()')
    check(await page.until('!document.querySelector("#library").open', 5), 'restore snapshot')
  }
  await page.press('back')
  await page.run('document.querySelector("#filter").value = "issues"; document.querySelector("#filter").dispatchEvent(new Event("input"))')
  check(await page.until('document.querySelectorAll("#results button").length === 1', 3), 'filter QA results')
  await page.run('window.prompt = () => "108.211, 16.055"')
  await page.press('add')
  await page.run('document.querySelector("#sign").value = "TEST"')
  await page.press('save')
  await page.run('document.querySelector("#filter").value = "signs"; document.querySelector("#filter").dispatchEvent(new Event("input"))')
  check(await page.run('document.querySelector("#results").textContent.includes("TEST")'), 'add sign by coordinate')
  await page.run(`window.confirm = () => true
    Object.defineProperty(navigator, 'geolocation', { value: {
      watchPosition: callback => {
        setTimeout(() => callback({ coords: { longitude: 108.2106, latitude: 16.055, accuracy: 5 } }), 30)
        return 4
      },
      clearWatch: id => { window.cleared = id }
    }})`)
  await page.run(`fetch('sample.geojson').then(r => r.json()).then(d => { window.fixture = JSON.stringify(d, (k,v) => k === 'sample' ? undefined : v) })`)
  await page.choose('file', 'route.geojson', 'window.fixture')
  check(await page.until('document.getElementById("status").textContent.includes("Đã nhập")', 3), 'import GPS test fixture')
  await page.press('live')
  check(await page.until('document.getElementById("gps-status").textContent.includes("GPS ±5 m")', 3), 'browser GPS simulation uses reported accuracy')
  await page.press('live')
  check(await page.run('window.cleared === 4'), 'release GPS watch')
  check(!page.errors.length, 'no page exceptions ' + page.errors.join(' '))
} finally {
  await page.close()
}
finish()
