// Drives a headless Chrome over its debugging protocol. No package needed: Node 22 or later
// (Node 20 with --experimental-websocket). Set CHROME to the path of Chrome when it is not google-chrome.
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

export const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

const failures = []
export const check = (ok, text) => { console.log(ok ? 'ok' : 'FAIL', text); if (!ok) failures.push(text) }

/** Prints the outcome and ends the program. */
export function finish () {
  console.log(failures.length ? `\n${failures.length} CHECKS FAILED` : '\nALL CHECKS PASSED')
  process.exit(failures.length ? 1 : 0)
}

/** `images`: directory of the screenshots. */
export async function startChrome (images, width = 1200, height = 800) {
  mkdirSync(images, { recursive: true })
  const profile = mkdtempSync(join(tmpdir(), 'demo-'))
  const chrome = spawn(process.env.CHROME ?? 'google-chrome', [
    '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
    '--no-first-run', '--enable-unsafe-swiftshader', `--window-size=${width},${height}`, 'about:blank'
  ], { stdio: 'ignore' })
  chrome.on('error', () => {})

  const portFile = join(profile, 'DevToolsActivePort')
  let target
  for (let i = 0; i < 120 && !target; i++) {
    await sleep(250)
    if (!existsSync(portFile)) continue
    const port = readFileSync(portFile, 'utf8').split('\n')[0]
    const pages = await fetch(`http://127.0.0.1:${port}/json`).then(r => r.json(), () => [])
    target = pages.find(p => p.type === 'page')
  }
  if (!target) throw new Error('Chrome did not start')

  const socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject })
  const waiting = new Map()
  const errors = [] // uncaught errors of the page
  let last = 0
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data)
    if (message.id) return waiting.get(message.id)(message.result ?? { error: message.error })
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.exception?.description ?? message.params.exceptionDetails.text)
  }
  const send = (method, params = {}) => new Promise(resolve => {
    waiting.set(++last, resolve)
    socket.send(JSON.stringify({ id: last, method, params }))
  })
  const run = async expression => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.value
  await send('Runtime.enable')
  await send('Page.enable')

  return {
    errors,
    run,
    send,
    open: url => send('Page.navigate', { url }),
    status: () => run('document.getElementById("status").textContent'),
    pick: mode => run(`document.querySelector('[name=mode][value=${mode}]').click()`),
    /** Gives the page a file, as if chosen in <input id>. `content` is an expression, evaluated in the page. */
    choose: (id, name, content) => run(`{
      const files = new DataTransfer()
      files.items.add(new File([${content}], ${JSON.stringify(name)}))
      document.getElementById('${id}').files = files.files
      document.getElementById('${id}').dispatchEvent(new Event('change'))
    }`),
    /** Converts an address and waits for the answer. */
    async convert (text, wait = true) {
      await run(`document.getElementById('address').open = true
        document.getElementById('address-query').value = ${JSON.stringify(text)}
        document.querySelector('#address-form button').click()`)
      for (let i = 0; wait && i < 120 && await run('document.getElementById("address-status").textContent') === 'Đang đổi...'; i++) await sleep(100)
    },
    press: id => run(`document.getElementById('${id}').click()`),
    async until (expression, seconds = 60) {
      for (let i = 0; i < seconds * 4; i++) {
        if (await run(expression)) return true
        await sleep(250)
      }
      return false
    },
    async click (x, y, wait = 400) {
      for (const type of ['mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 })
      await sleep(wait)
    },
    async key (key, text) {
      await send('Input.dispatchKeyEvent', { type: 'keyDown', key, code: key, text, windowsVirtualKeyCode: { Enter: 13, Escape: 27, Tab: 9 }[key] })
      await send('Input.dispatchKeyEvent', { type: 'keyUp', key, code: key })
      await sleep(100)
    },
    shot: async name => writeFileSync(join(images, `${name}.png`), Buffer.from((await send('Page.captureScreenshot')).data, 'base64')),
    async close () {
      const gone = new Promise(resolve => chrome.once('exit', resolve))
      chrome.kill()
      await gone
      try { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) } catch {}
    }
  }
}
