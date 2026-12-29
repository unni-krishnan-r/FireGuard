import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { randomUUID } from 'node:crypto'
import { mkdtempSync, readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import assert from 'node:assert/strict'
import { assets, server } from './server.mjs'
import { registry } from './registry.mjs'

// One disposable Chrome, an anonymous pipe and an in-memory simulator.
const records = process.argv.includes('--records')
const files = await assets(records ? 'index.html' : 'buildings.html')
const cloud = process.argv.includes('--cloud') ? (await import('./firebase.mjs')).emulator() : null
const route = '/?mode=emulator&buildings=1'
const app = (
  records
    ? createServer((req, res) => {
        const file = files.get(req.url === route ? '/' : req.url)
        if (!file) return res.writeHead(404).end()
        res.setHeader(
          'Content-Security-Policy',
          "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' http://127.0.0.1:8080 http://127.0.0.1:9099",
        )
        res.writeHead(200, { 'Content-Type': file.type }).end(file.body)
      })
    : server(registry(':memory:', Date.now, cloud), files)
).listen(0, '127.0.0.1')
await once(app, 'listening')
const url = 'http://127.0.0.1:' + app.address().port + '/'
const profile = mkdtempSync(join(tmpdir(), 'fireguard-browser-'))
const chrome = spawn(
  join(process.env.ProgramFiles, 'Google/Chrome/Application/chrome.exe'),
  [
    '--headless=new',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-background-networking',
    '--user-data-dir=' + profile,
    '--remote-debugging-pipe',
    'about:blank',
  ],
  { windowsHide: true, stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] },
)
let serial = 0,
  sessionId,
  buffer = ''
const pending = new Map()
chrome.stdio[4].setEncoding('utf8').on('data', (chunk) => {
  const messages = (buffer + chunk).split('\0')
  buffer = messages.pop()
  for (const message of messages) {
    const { id, result, error } = JSON.parse(message)
    const callback = pending.get(id)
    if (callback) {
      pending.delete(id)
      callback(result, error)
    }
  }
})
function command(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++serial
    const timer = setTimeout(() => reject(Error('Timeout ' + method + ' #' + id)), 10000)
    pending.set(id, (result, error) => {
      clearTimeout(timer)
      if (error) reject(Error(method + ' failed'))
      else resolve(result)
    })
    chrome.stdio[3].write(JSON.stringify({ method, params, id, sessionId }) + '\0')
  })
}
async function evaluate(expression) {
  const { result, exceptionDetails } = await command('Runtime.evaluate', { expression, returnByValue: true })
  assert(!exceptionDetails)
  return result.value
}
async function wait(expression, label) {
  for (let i = 0; i < 100; i++) {
    if (await evaluate(expression)) return
    await delay(100)
  }
  throw Error('Timeout waiting for ' + label + ' · ' + (await evaluate('document.body.innerText')))
}
const visible = (label) => wait('document.body.innerText.includes(' + JSON.stringify(label) + ')', label)
const click = (label) =>
  wait(
    `(()=>{const b=[...document.querySelectorAll('button')].find(b=>!b.disabled && b.textContent.trim()===${JSON.stringify(label)});if(!b)return false;b.click();return true})()`,
    label,
  )
const fill = async (fields) => {
  for (const [name, value] of Object.entries(fields))
    await evaluate(`document.querySelector('[name="${name}"]').value=${JSON.stringify(value)}`)
}
try {
  const { targetId } = await command('Target.createTarget', { url: 'about:blank' })
  ;({ sessionId } = await command('Target.attachToTarget', { targetId, flatten: true }))
  await command('Page.navigate', { url: records ? url.slice(0, -1) + route : url })
  if (records) {
    await command('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true })
    assert.equal(process.env.FIRESTORE_EMULATOR_HOST, '127.0.0.1:8080')
    assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST, '127.0.0.1:9099')
    await visible('Sign in locally')
    await fill({ email: 'reader@example.invalid', password: JSON.parse(readFileSync(0, 'utf8')) })
    await click('Sign in locally')
    await visible('Open building')
    await fill({ site: 'North' })
    await click('Open building')
    await visible('North · officer')
    await visible('B1-F1-R1')
    await visible('Stale')
    await visible('24.5 °C')
    await visible('Unavailable')
      await visible('Invalid')
      await visible('4095 · Saturated · Uncalibrated')
      await visible('ESP1 → ESP-M')
      await visible('Last reported open')
      await click('Confirm receipt')
      await visible('Receipt confirmed by you')
      assert(await evaluate('document.documentElement.scrollWidth<=390'), 'mobile records viewport')
      await command('Page.reload')
      await delay(600)
      await visible('Open building')
      await fill({ site: 'North' })
      await click('Open building')
      await visible('Receipt confirmed by you')
      await click('Acknowledge')
      await visible('Acknowledgement recorded')
    await fill({ site: 'South' })
    await click('Open building')
    await visible('Building unavailable')
    assert(!(await evaluate("document.body.innerText.includes('B1-F1-R1')")))
    console.log('Browser passed · authorized building records, stale data and cleared denied view')
  } else {
    await click('Register a test account')
    await fill({ login: 'owner', password: randomUUID() })
    await click('Create account')
    await visible('Set up your first building')
    if (cloud) await visible('Firebase emulator')
    await fill({ name: 'North' })
    await click('Create building')
    await visible('Floor name')
    await fill({ name: 'Ground' })
    await click('Add floor')
    await visible('Room name')
    await evaluate("document.querySelectorAll('[name=name]')[1].value='Laboratory'")
    await fill({ code: '101' })
    await click('Add room')
    await visible('B1-F1-R101')
    await click('Devices')
    await click('New gateway')
    await click('Pair gateway')
    await click('New room node')
    await click('Pair node')
    await visible('Last seen')
    await click('Simulate warning')
    await visible('Active drills')
    await visible('WARNING')
    await click('Confirm receipt')
    await visible('Received ·')
    await click('Escalate to critical')
    await visible('CRITICAL')
    await visible('Dry run complete')
    await click('Incidents (1)')
    await click('Acknowledge')
    await visible('Acknowledged by owner')
    await click('Devices')
    await click('End drill')
    await click('Incidents')
    await visible('Resolved notifications (1)')
    await evaluate('document.querySelector("summary").click()')
    await click('Dismiss')
    await wait('!document.querySelector("summary")', 'dismissed from inbox')
    await visible('Acknowledged by owner')
    await click('Building')
    await visible('Building name')
    await fill({ name: 'South' })
    await click('Create building')
    await visible('B2 · owner')
    await click('Monitoring')
    await visible('No rooms have been added.')
    assert(!(await evaluate("document.body.innerText.includes('Laboratory')")))
    await command('Page.reload')
    await delay(700)
    await visible('B2 · owner')
    await command('Emulation.setDeviceMetricsOverride', {
      width: 390,
      height: 844,
      deviceScaleFactor: 1,
      mobile: true,
    })
    await evaluate(
      `(()=>{const s=document.querySelector('[aria-label=Building]');s.selectedIndex=0;s.dispatchEvent(new Event('change',{bubbles:true}))})()`,
    )
    await visible('Laboratory')
    await visible('ADC')
    await evaluate("document.querySelector('.room-link').click()")
    await visible('Environmental trends')
    await evaluate(`document.querySelector('[aria-label="Close dialog"]').click()`)
    assert(await evaluate('document.documentElement.scrollWidth<=390'), 'mobile viewport')
    await command('Page.reload')
    await visible('B1-F1-R101')
    await evaluate("document.querySelector('a[href*=demo]').click()")
    await visible('My buildings')
    await evaluate(`document.querySelector('a[href="/"]').click()`)
    await visible('B1-F1-R101')
    await click('Sign out')
    await visible('Register a test account')
    console.log(
      'Browser passed · registration, two buildings, pairing, incident lifecycle, mobile switch, reload and logout',
    )
  }
} finally {
  chrome.kill()
  app.close()
}
