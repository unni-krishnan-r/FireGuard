/** Standalone production render on a loopback-only test page. No emulator or Firebase client. */
import assert from 'node:assert/strict'
import {spawn, execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {createServer} from 'node:http'
import {mkdtemp, mkdir, readFile, rm, writeFile} from 'node:fs/promises'
import {join, resolve} from 'node:path'
import {tmpdir} from 'node:os'
import {gzipSync} from 'node:zlib'
import {build} from 'vite'
import {sessions, statusState, project, maxEvents, freshness} from '../../../src/receipts.ts'

const commit = execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim()
assert.equal(commit,'ad3e38d1271edcb1948c21ce05b73db69f27c48d')
execFileSync('git',['diff','--quiet','HEAD','--','src','vite.config.ts','index.html','package-lock.json'])
const start=performance.now()
const stats=values=>{
  const x=values.slice().sort((a,b)=>a-b)
  const q=p=>{
    const i=(x.length-1)*p, a=Math.floor(i)
    return +(x[a]+(i-a)*(x[Math.ceil(i)]-x[a])).toFixed(4)
  }
  return {n:x.length,p50:q(.5),p95:q(.95),p99:q(.99),max:q(1)}
}
const session=sessions[0]
assert.equal(session.rooms.length,3)
const report={schema:'fireguard.status.v1',binding:session.binding,updated_ms:100000,expires_ms:135000,
  acquisition:'healthy',storage:'healthy',detection:'healthy',sync:'unknown',pending:0,deferred:0,dead:0}
const status={}
for(const delta of [-2001,-2000,34999,35000,35001]){
  status[delta]=statusState(session,report,true,100000+delta)
}
assert.deepEqual(Object.values(status).sort(),['Current','Current','Expired','Expired','Unavailable'])
assert.equal(statusState(session,report,false,101000),'Disconnected')
assert.equal(statusState(session,{...report,binding:sessions[1].binding},true,101000),'Unavailable')
const staleAfterExpiry=statusState(session,report,true,135001)
const afterWallRollback=statusState(session,report,true,125000)
const backfill=freshness(2,100000,100001,true,97000)
const windows=session.rooms.flatMap(room=>[
  ...Array.from({length:60},(_,at)=>({kind:'telemetry',room,at,temp:25})),
  {kind:'severity',room,at:61,action:'close',incident:'synthetic'}])
for(let i=0;i<60;i++) windows.push({kind:'incident',room:session.rooms[i%3],at:i+.1,action:'close',incident:'synthetic'})
assert.equal(windows.length,maxEvents)
assert.throws(()=>project(session,[...windows,windows[0]]))
const durations=[]
for(let i=0;i<2200;i++){
  const t=performance.now()
  const result=project(session,windows)
  if(i>=200)durations.push(performance.now()-t)
  assert.equal(result.incidents.length,60)
}

// Inject measurement only in the temporary server response, never in production files.
async function probe(){
  const frame=()=>new Promise(done=>requestAnimationFrame(done))
  const heading=()=>document.querySelector('main h1')?.textContent
  while(heading()!=='Overview')await frame()
  const first=performance.now()
  const switches=[]
  for(let i=0;i<44;i++){
    const target=i%2?'Overview':'Incident history'
    await frame()
    const start=performance.now()
    document.querySelector('aside nav button[title="'+target+'"]').click()
    while(heading()!==target)await frame()
    await frame()
    if(i>=4)switches.push(performance.now()-start)
  }
  const payload={first,switches,fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime,
    width:innerWidth,height:innerHeight,engine:navigator.userAgent.match(/HeadlessChrome\/[\d.]+/)?.[0]}
  await fetch('/measurement',{method:'POST',body:JSON.stringify(payload)})
}

const tmp=await mkdtemp(join(tmpdir(),'fg-d04-ui-'))
const out=join(tmp,'dist')
const resultDir=resolve(process.argv[2])
let browser,server,timer
try {
  delete process.env.FIREGUARD_VIEWER_JSON
  delete process.env.FIREGUARD_VIEWER_ORIGIN
  const t0=performance.now()
  const buildResult=await build({envFile:false,build:{outDir:out,emptyOutDir:false}})
  const build_s=+(0.001*(performance.now()-t0)).toFixed(3)
  const files=new Map()
  const sizes={}
  for(const {fileName} of buildResult.output){
    const b=await readFile(join(out,fileName))
    sizes[fileName]={bytes:b.length,gzip:gzipSync(b).length}
    files.set('/'+fileName,b)
  }
  files.set('/favicon.png',await readFile(join(out,'favicon.png')))
  const html=files.get('/index.html').toString()
  files.set('/',Buffer.from(html.replace('</body>','<script>('+probe.toString()+')()</script></body>')))
  const measurement=new Promise((done,reject)=>{
    timer=setTimeout(()=>reject(Error('render timeout')),45000)
    server=createServer(async(req,res)=>{
      if(req.url==='/measurement' && req.method==='POST' && req.headers.origin===origin){
        let body=''
        for await(const data of req){
          body+=data
          if(body.length>4096){res.writeHead(413).end(); return}
        }
        res.writeHead(204).end()
        try {done(JSON.parse(body))} catch(e){reject(e)}
        return
      }
      const file=files.get(req.url)
      if(!file){res.writeHead(404).end();return}
      res.writeHead(200,{'Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:",
        'Content-Type':req.url.endsWith('.css')?'text/css':req.url.endsWith('.js')?'text/javascript':
          req.url.endsWith('.png')?'image/png':'text/html; charset=utf-8'}).end(file)
    })
  })
  server.listen(0,'127.0.0.1')
  await once(server,'listening')
  const origin='http://127.0.0.1:'+server.address().port
  browser=spawn(join(process.env.ProgramFiles,'Google/Chrome/Application/chrome.exe'),[
    '--headless=new','--no-first-run','--no-default-browser-check','--disable-sync','--disable-extensions',
    '--disable-background-networking','--disable-component-update','--window-size=1440,960',
    '--user-data-dir='+join(tmp,'profile'),'--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    origin+'/'],{stdio:'ignore',windowsHide:true})
  const r=await Promise.race([measurement,once(browser,'exit').then(()=>{throw Error('browser stopped')})])
  assert.equal(r.switches.length,40)
  assert(Number.isFinite(r.first)&&Number.isFinite(r.fcp))
  const result={commit,node:process.version,build_s,sizes,status,staleAfterExpiry,afterWallRollback,backfill,
    projection_243_ms:stats(durations),browser:r.engine,viewport:[r.width,r.height],
    first_heading_ms:r.first,fcp_ms:r.fcp,switch_two_frames_ms:stats(r.switches),
    node_max_rss_kib:process.resourceUsage().maxRSS,elapsed_s:+((performance.now()-start)/1000).toFixed(3)}
  await mkdir(resultDir,{recursive:true})
  await writeFile(join(resultDir,'dashboard.json'),JSON.stringify(result,null,2)+'\n',{flag:'wx'})
  console.log(JSON.stringify(result))
} finally {
  clearTimeout(timer)
  if(browser && browser.exitCode===null && browser.pid){
    const closed=once(browser,'exit')
    browser.kill()
    await closed
  }
  server?.close()
  await rm(tmp,{recursive:true,force:true,maxRetries:6,retryDelay:300})
}
