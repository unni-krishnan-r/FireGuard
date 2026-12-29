// Headless production-build smoke test. Only a disposable profile and local Vite preview.
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'
import { mkdtemp, mkdir, readFile, writeFile } from 'node:fs/promises'
import { join, dirname } from 'node:path'
import { preview } from 'vite'
import assert from 'node:assert/strict'

const local = '127.0.0.1'
const fg3 = process.env.FG_EMULATOR_SCENARIO === '--fg3'
const drill = process.env.FG_EMULATOR_SCENARIO === '--check-drill'
const loopback = process.env.FG_EMULATOR_SCENARIO === '--local'
// The automated FG3 fixture must never reuse the operational viewer's origin.
const server = loopback || drill ? null : await preview({preview:{host:local, port:fg3 ? 0 : 8443, strictPort:true},logLevel:'silent',
  build:fg3 ? {outDir:join(dirname(process.env.FG_TEST_DB),'web')} : {}})
const address = server?.httpServer.address()
if (fg3) assert(address.address === local && address.port > 0 && address.port !== 8443)
const profile = await mkdtemp(join(dirname(process.env.FG_TEST_DB), 'chrome-'))
const browser = spawn(join(process.env.ProgramFiles, 'Google/Chrome/Application/chrome.exe'), [
  '--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--user-data-dir='+profile, '--remote-debugging-address='+local, '--remote-debugging-port=0', 'about:blank',
], {windowsHide:true, stdio:'ignore'})
const ended = once(browser,'exit')
const url = drill ? 'http://127.0.0.1:'+Number(process.env.FG_DRILL_PORT)+'/?mode=emulator&session=fg3&drill=1' :
  loopback ? null : 'http://'+local+':'+address.port+'/?mode=emulator'+(fg3 ? '&session=fg3' : '')
let socket, serial=0
const pending = new Map()

async function until(predicate, label, timeout=15000) {
  const end = Date.now()+timeout
  while(Date.now()<end) {
    if (await predicate()) return
    await delay(120)
  }
  throw Error('Dashboard timeout at '+label)
}

function command(method, params={}) {
  return new Promise((resolve,reject) => {
    const id = ++serial
    pending.set(id, {resolve,reject})
    socket.send(JSON.stringify({id,method,params}))
  })
}

async function evaluate(expression) {
  const result = await command('Runtime.evaluate',{expression,returnByValue:true})
  if (result.exceptionDetails) throw Error('Dashboard script assertion failed')
  return result.result.value
}

async function visible(...words) {
  await until(()=>evaluate(JSON.stringify(words)+'.every(w => document.body.innerText.includes(w))'),words.join(', '),drill ? 45000 : 15000)
}

async function exercise(role) {
  assert(['user','officer'].includes(role))
  await run({action:'login', email:role+'@example.invalid', password:process.env['FG_DRILL_'+role.toUpperCase()]})
  await visible('Test '+role+' inbox','Synthetic FG3','B41-F1-R1','Unavailable','Invalid','Receiving')
  const rows = await evaluate('Array.from(document.querySelectorAll("tbody tr"),r=>r.innerText)')
  assert(rows[1].includes('Unavailable') && rows[1].includes('181') && rows[1].includes('DEGRADED'))
  assert(rows[2].includes('Invalid') && !rows[2].includes('CRITICAL'))
  const click = label=>until(()=>evaluate('(()=>{const button=Array.from(document.querySelectorAll("button")).find(b=>!b.disabled && b.textContent==='+JSON.stringify(label)+'); if(!button) return false; button.click(); return true})()'),label)
  if (role==='officer') await click('Simulate threat')
  else assert(!await evaluate('document.body.innerText.includes("Simulate threat")'))
  await visible('Simulated · Emergency alert','Simulated · B41-F1-R1 · CRITICAL · Active')
  const id = await evaluate('document.querySelector("[data-notification]").dataset.notification')
  assert.match(id,/^[a-f0-9]{24}$/)
  assert((await evaluate('document.querySelector(".room-alert").innerText')).includes(id))
  await click('Acknowledge')
  await visible('User · Acknowledged','Officer · Acknowledged')
  await command('Page.reload')
  await delay(800)
  await visible('Test '+role+' inbox','User · Acknowledged','Officer · Acknowledged',id)
  assert.equal(await evaluate('document.querySelectorAll("[data-notification]").length'),1)
  assert(await evaluate('document.querySelector("[data-notification] button") === null'))
  if (role==='officer') await click('End simulated threat')
  await visible('Simulated · B41-F1-R1 · CRITICAL · Resolved','Closed',id)
  await until(()=>evaluate('document.querySelectorAll(".room-alert").length===0'),'alert dismissed')
  console.log('Browser passed',role,'delivery, acknowledgement, reload and resolution')
}

async function capture(name) {
  await delay(400)
  // Keep the approved Batch L evidence intact on subsequent regression runs.
  const path = join(dirname(process.env.FG_TEST_DB),'screenshots')
  await mkdir(path,{recursive:true})
  const {data} = await command('Page.captureScreenshot',{format:'png',captureBeyondViewport:true})
  await writeFile(join(path,name+'.png'),Buffer.from(data,'base64'))
}

let origin
async function run({action,email,password}) {
  switch(action) {
    case 'loopback':
      await command('Page.navigate',{url:'http://127.0.0.1:8765/?mode=local'})
      await visible('Unlock viewer')
      await evaluate('document.querySelector("[name=password]").value='+JSON.stringify(password))
      await evaluate('document.querySelector("form").requestSubmit()')
      await visible('Cloud disabled','Status Current','Authenticated FG3','Emergency alert · B41-F1-R1','66 °C','Opened')
      await visible('51 %','Invalid','197','1710','GAS UNAVAILABLE','TEMP UNAVAILABLE')
      assert.equal(await evaluate('document.querySelectorAll("tbody tr")[2].cells[3].innerText'),'Invalid')
      await evaluate('(()=>{const s=document.querySelector("[aria-label=\\"Sensor history signal\\"]");s.value="optical";s.dispatchEvent(new Event("change",{bubbles:true}))})()')
      await until(()=>evaluate('document.querySelector(".chart-area").getAttribute("aria-label")==="Room Flame raw ADC time series"'),'flame ADC history')
      await evaluate('document.querySelector("header button").click()')
      await visible('Unlock viewer')
      assert(!await evaluate('document.body.innerText.includes("B41-F1-R1")'))
      break
    case 'login':
      await command('Page.navigate',{url})
      await visible('Sign in locally')
      await evaluate('document.querySelector("[name=email]").value='+JSON.stringify(email))
      await evaluate('document.querySelector("[name=password]").value='+JSON.stringify(password))
      await evaluate('document.querySelector("form").requestSubmit()')
      await visible('Session overview','Connected')
      break
    case 'normal':
      await visible('NORMAL','70 s','B1-F2-R3','Status Current','Sync healthy','Pending 0')
      assert.equal(await evaluate('document.querySelectorAll("tbody tr").length'),3)
      await capture('normal')
      break
    case 'fg3Active': {
      await visible('Synthetic FG3','Last verified (UTC)','CRITICAL','Escalated','Opened','GAS UNAVAILABLE','Status Current')
      const rows = await evaluate('Array.from(document.querySelectorAll("tbody tr"),r=>r.innerText)')
      assert.equal(rows.length,3)
      assert(['B41-F1-R1','66 °C','53 %','310','1850','CRITICAL','Active','8.02 s'].every(s=>rows[0].includes(s)))
      assert(/\d{4}-\d\d-\d\dT.*Z/.test(rows[0]))
      assert(rows[1].includes('DEGRADED') && rows[1].includes('Unavailable'))
      assert(!rows[2].includes('CRITICAL') && rows[2].includes('B41-F1-R3'))
      assert(rows[2].includes('GAS SATURATED') && rows[2].includes('DEGRADED'))
      assert.deepEqual(await evaluate('Array.from(document.querySelectorAll("td[data-label=\\"MQ-2 ADC\\"]"),c=>c.innerText)'),
        ['310','Unavailable','0'])
      await visible('Emergency alert · B41-F1-R1')
      assert.equal(await evaluate('document.querySelectorAll(".room-alert[role=alert]").length'),1)
      await command('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true})
      await until(()=>evaluate('document.documentElement.scrollWidth<=390 && getComputedStyle(document.querySelector("tbody tr")).display==="grid"'),'mobile layout')
      await command('Emulation.clearDeviceMetricsOverride')
      await command('Page.reload')
      await delay(800)
      await visible('CRITICAL','Stale','Active ·')
      break
    }
    case 'fg3Closure':
      await until(()=>evaluate('document.querySelector("tbody tr")?.innerText.includes("Closed") && document.querySelector("tbody tr").innerText.includes("Stale")'),'FG3 closure',42000)
      await visible('Closed','Escalated','Opened','OFFLINE','Status Current')
      assert.equal(await evaluate('document.querySelectorAll(".room-alert").length'),0)
      assert.equal(await evaluate('document.querySelectorAll(".list-row").length'),3)
      assert.equal(await evaluate('document.querySelectorAll(".metric-value")[1].innerText'),'0')
      break
    case 'watch':
      await visible('WATCH','Opened','76 s')
      assert(await evaluate('document.querySelectorAll("tbody tr")[1].innerText.includes("Unavailable")'))
      break
    case 'critical':
      await visible('CRITICAL','Escalated','Opened','78 s')
      await capture('critical')
      await visible('Stale')
      break
    case 'reload':
      await command('Page.reload')
      await delay(800)
      await visible('Age unknown','CRITICAL','Escalated')
      break
    case 'denied':
      await evaluate('const s=document.querySelector("[aria-label=Session]"); s.value="Seminar"; s.dispatchEvent(new Event("change",{bubbles:true}))')
      await visible('Access denied')
      assert(!await evaluate('document.body.innerText.includes("CRITICAL")'))
      await evaluate('const original=document.querySelector("[aria-label=Session]"); original.value="Lab exercise"; original.dispatchEvent(new Event("change",{bubbles:true}))')
      await visible('CRITICAL','Age unknown')
      await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Reconnect").click()')
      await visible('Connected','CRITICAL')
      origin=await evaluate('performance.timeOrigin')
      break
    case 'expired':
      await until(()=>evaluate('document.body.innerText.includes("Status Expired")'),'expiry',42000)
      assert(!await evaluate('document.body.innerText.includes("Sync healthy")'))
      await capture('expired')
      break
    case 'prior':
      await until(()=>evaluate('document.body.innerText.includes("Pending 4")'),'listener restart',42000)
      assert.equal(await evaluate('performance.timeOrigin'),origin)
      await visible('CRITICAL','78 s','Deferred 10','Status Current','Connected')
      await capture('backlog')
      break
    case 'closure':
      await visible('Closed','Escalated','Opened','86 s','NORMAL')
      await until(()=>evaluate('document.querySelector("tbody tr").innerText.includes("UNKNOWN") && document.querySelector("tbody tr").innerText.includes("86 s")'),'closure during startup')
      assert.equal(await evaluate('document.querySelectorAll(".metric-value")[1].innerText'),'0')
      await capture('closure')
      break
    case 'recovered':
      await until(()=>evaluate('document.querySelector("tbody tr").innerText.includes("NORMAL") && document.querySelector("tbody tr").innerText.includes("120 s")'),'room recovery')
      await visible('Pending 0','Deferred 0','Sync healthy')
      await capture('recovered')
      break
    case 'large':
      // Bulk seeding has no publisher. Do not capture the previous run's heartbeat.
      await until(()=>evaluate('document.body.innerText.includes("Status Expired")'),'fixture expiry',42000)
      await visible('10800 s','CRITICAL','60 records')
      await visible('+10800s · Incident')
      await until(()=>evaluate('document.querySelectorAll(".metric-value")[1].innerText==="1"'),'active incident')
      await evaluate('Array.from(document.querySelectorAll("button")).filter(b=>b.textContent==="Older")[0].click()')
      await visible('Historical page')
      await visible('+10562s to +10680s')
      await evaluate('Array.from(document.querySelectorAll("button")).filter(b=>b.textContent==="Older")[1].click()')
      const incidentTimes = 'Array.from(document.querySelectorAll(".list-row p"),p=>Number(p.textContent.split("s")[0]))'
      // Wait for the async incident query itself, independent of chart and footer text.
      await until(async()=> (await evaluate(incidentTimes))[0]===10440,'older incident cursor')
      const olderTimes = await evaluate(incidentTimes)
      assert.equal(olderTimes.length,60)
      assert.equal(olderTimes[0],10440)
      assert(olderTimes.every(t=>t<10800))
      assert.equal(await evaluate('document.querySelectorAll(".metric-value")[1].innerText'),'1')
      assert(await evaluate('document.querySelector("tbody tr").innerText.includes("10800 s")'))
      await capture('large')
      await evaluate('Array.from(document.querySelectorAll("button")).filter(b=>b.textContent==="Latest")[1].click()')
      await visible('+10800s · Incident')
      assert.equal((await evaluate(incidentTimes))[0],10800)
      await evaluate('Array.from(document.querySelectorAll("button")).filter(b=>b.textContent==="Latest")[0].click()')
      await visible('+10682s to +10800s')
      await capture('latest')
      await evaluate('document.querySelector("button").click()')
      await visible('Sign in locally')
      assert(!await evaluate('document.body.innerText.includes("B1-F1-R1")'))
      break
    default: throw Error('Unknown case')
  }
}

try {
  let port
  await until(async () => {
    try { port = Number((await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]) }
    catch { return false }
    return Number.isInteger(port) && port>0
  },'isolated Chrome')
  const targets = await (await fetch('http://'+local+':'+port+'/json/list')).json()
  const target = targets.find(t=>t.type==='page' && t.url==='about:blank')
  assert(target.webSocketDebuggerUrl.startsWith('ws://'+local+':'+port+'/'))
  socket = new WebSocket(target.webSocketDebuggerUrl)
  socket.onmessage = ({data})=>{
    const {id,error,result}=JSON.parse(data)
    if (!pending.has(id)) return
    const request=pending.get(id)
    pending.delete(id)
    if(error) request.reject(Error('Chrome command failed'))
    else request.resolve(result)
  }
  await once(socket,'open')
  await command('Emulation.setDeviceMetricsOverride',{width:1440,height:1050,deviceScaleFactor:1,mobile:false})
  const work = dirname(process.env.FG_TEST_DB)
  if (drill) {
    const role = process.env.FG_DRILL_ROLE
    await until(()=>existsSync(join(work,'go.drill')) || existsSync(join(work,'stop')),'drill provisioning',90000)
    if (!existsSync(join(work,'stop'))) {
      await exercise(role)
      await writeFile(join(work,'ok.'+role),'')
    }
  }
  const actions = drill ? [] : loopback ? ['loopback'] : fg3 ? ['login','fg3Active','fg3Closure'] :
    ['login','normal','watch','critical','reload','denied','expired','prior','closure','recovered','large']
  for (const action of actions) {
    await until(()=>existsSync(join(work,'go.'+action)) || existsSync(join(work,'stop')),action,350000)
    if (existsSync(join(work,'stop'))) break
    await run({action,email:'demo@example.invalid',password:process.env.FG_LOCAL_ACCOUNT})
    console.log('Browser passed',action)
    await writeFile(join(work,'ok.'+action),'')
  }
} catch(error) {
  await writeFile(join(dirname(process.env.FG_TEST_DB),'failed'),'')
  throw error
} finally {
  if(socket?.readyState===1) {
    await command('Browser.close').catch(()=>{})
    socket.close()
  } else browser.kill()
  await ended
  server?.httpServer.close()
}
