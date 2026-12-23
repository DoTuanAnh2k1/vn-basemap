#!/usr/bin/env node
// Open the page of the API in a headless Chrome and try every request. See chrome.mjs for Chrome.
//
//   python3 addons/tests/test_api.py --serve 8092 &       only when no add-on runs
//   node addons/tests/check_api_page.mjs http://localhost:8092 <image directory> search,gis,routing,address
//
// The last argument names the add-ons that are running. Exits with 1 on failure.
import { check, finish, sleep, startChrome } from './chrome.mjs'

const [address, images, names = ''] = process.argv.slice(2)
if (!images) { console.error('Usage: check_api_page.mjs <address> <image directory> [running add-ons]'); process.exit(1) }
const running = names.split(',')
const base = address.replace(/\/$/, '')
const spec = await fetch(`${base}/openapi.json`).then(response => response.json())
const operations = Object.values(spec.paths).flatMap(Object.values)

const chrome = await startChrome(images)
const { run, until } = chrome
const inside = (id, selector) => `document.querySelector('#${id} ${selector}')`
/** Presses the button of an operation and gives the line below it, such as "HTTP 200, 12 ms". */
async function send (id) {
  await run(`${inside(id, 'form button')}.click()`)
  await until(`/HTTP|Không/.test(${inside(id, '.output p')}.textContent)`, 40)
  return { line: await run(`${inside(id, '.output p')}.textContent`), body: await run(`${inside(id, '.answer')}.textContent`), command: await run(`${inside(id, '.command')}.textContent`) }
}

try {
  await chrome.open(`${base}/`)
  check(await until('document.querySelectorAll("article").length && document.getElementById("addons").textContent'), 'the page is ready')
  check(await run('document.querySelectorAll("article").length') === operations.length, `${operations.length} operations`)
  const off = ['search', 'gis', 'routing', 'address'].filter(name => !running.includes(name))
  const status = await run('document.getElementById("addons").textContent')
  check(off.length ? off.every(name => status.includes(name)) : status.includes('Mọi tiện ích'), status)
  check(await run('document.querySelectorAll(".off").length') === operations.filter(o => off.includes(o['x-addon'])).length, 'the add-ons that do not run are marked')
  await chrome.shot('api')

  for (const { operationId: id, 'x-addon': addon } of operations) {
    const { line, body, command } = await send(id)
    const wanted = addon && !running.includes(addon) ? 503 : 200
    check(line?.startsWith(`HTTP ${wanted},`) && body.length > 20 && command.startsWith('curl ') && command.includes(`${base}/v1/`), `${id}: ${line} ${body?.slice(0, 80).replace(/\s+/g, ' ')}`)
    // Behind the gateway, which lets 20 requests through at once and then 5 a second.
    if (base.includes('/api')) await sleep(250)
  }
  check((await run('document.getElementById("convert_address-geocode").value')) === 'false', 'the examples are filled in')

  await run('document.getElementById("wgs84_to_vn2000-lat").value = "108.2"')
  const refused = await send('wgs84_to_vn2000')
  check(refused.line.startsWith('HTTP 400') && refused.body.includes('"lat"'), `a mistake is explained: ${refused.line}`)
  await run('document.getElementById("convert_addresses").scrollIntoView()')
  await chrome.shot('api-answers')
  const fields = await run(`[...document.querySelectorAll('#convert_address details:first-of-type td:first-child')].map(cell => cell.textContent).join(' ')`)
  check(fields.includes('candidates[].commune.code') && fields.includes('result.address'), 'fields of an answer')

  const elsewhere = await run('performance.getEntriesByType("resource").map(entry => entry.name).filter(name => !name.startsWith(location.origin) && !name.startsWith("data:"))')
  check(elsewhere?.length === 0, `nothing comes from elsewhere ${elsewhere}`)
  check(await run('fetch("https://example.com").then(() => false, () => true)'), 'and the browser would refuse it')

  await chrome.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 800, deviceScaleFactor: 2, mobile: true })
  await chrome.open(`${base}/?phone#get_route`)
  await until('document.querySelectorAll("article").length')
  await sleep(300)
  check(await run('document.documentElement.scrollWidth <= innerWidth'), 'fits a phone')
  check(Math.abs(await run('document.getElementById("get_route").getBoundingClientRect().top')) < 40, 'a link to an operation leads there')
  await chrome.shot('api-phone')
  check(!chrome.errors.length, `no script error ${chrome.errors[0] ?? ''}`)
} catch (error) {
  check(false, error.stack)
} finally {
  await chrome.close()
}
finish()
