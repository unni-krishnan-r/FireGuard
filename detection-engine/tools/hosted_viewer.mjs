// Build only. Never deploy or read the private Firebase account, key or ledger.
import {readFileSync,existsSync,writeFileSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {build} from 'vite'
import {createHash} from 'node:crypto'
import {approvedViewer} from '../../src/commissioning.ts'

const [directory,flag]=process.argv.slice(2)
if(!directory || (flag && !['--fixture','--session','--phone'].includes(flag))) throw Error('Expected release directory or --fixture')
const fixture=flag==='--fixture'
const json=path=>JSON.parse(readFileSync(path,'utf8').replace(/^\uFEFF/,''))
let viewer
if (fixture) {
  const binding=json('simulation/inventory.example.json').bindings[0]
  const stream=createHash('sha256').update(JSON.stringify(['fg3-gateway:'+binding.gateway,false])).digest('hex').slice(0,16)
  viewer={enabled:true,projectId:'fg-example',location:'asia-south1',apiKey:'AIza'+'x'.repeat(35),
    appId:'1:123456:web:abcd',origin:'https://example.invalid',vapidKey:'B'+'x'.repeat(86),
    session:{site:binding.site,session:'FireGuard',binding,fg3:true,rooms:Object.keys(binding.nodes),stream}}
} else {
  viewer=json(join(directory,'viewer.json'))
  const {origin,vapidKey}=flag==='--session' ? {origin:'https://'+viewer.projectId+'.web.app'} : json(join(directory,'hosting.json'))
  if(origin!=='https://'+viewer.projectId+'.web.app' || (flag!=='--session' && typeof vapidKey!=='string')) throw Error('Check hosting origin and public Web Push key')
  viewer={...viewer,origin,vapidKey}
}
const approved=approvedViewer(viewer,viewer.origin)
if(!approved || !approved.registration.fg3 || !approved.registration.binding.relay) throw Error('Invalid viewer')
const phone=flag==='--phone'
if(phone !== (approved.options.projectId==='fireguard-h52-7b4c91') ||
    (phone && approved.registration.site!=='SIMULATION')) throw Error('Phone drill project mismatch')
process.env.FIREGUARD_VIEWER_JSON=JSON.stringify(viewer)
process.env.FIREGUARD_VIEWER_ORIGIN=viewer.origin
const outDir=resolve('detection-engine/generated',phone?'h52-phone':fixture?'hosted-fixture':flag==='--session'?'h51-session':'hosted')
await build({build:{outDir,emptyOutDir:true}})
if(!existsSync(join(outDir,'fireguard-sw.js'))) throw Error('Missing browser worker')
if (flag==='--session' && approved.options.projectId==='fireguard-2027') {
  // Keep the commissioned session pin. Do not enable the separate projection worker policy.
  const {stream,binding}=approved.registration
  const [reader, projections]=readFileSync('firestore.operational.rules','utf8').split('    // Derived FG3 views only.')
  const marker='return database =='
  if (!projections || reader.split(marker).length!==2 || !/^[0-9a-f]{16}$/.test(stream) ||
      !/^[a-f0-9-]{36}$/.test(binding.demo_id)) throw Error('Invalid session rules template')
  const pinned=reader.replace(marker,`return stream == '${stream}' && sid == '${binding.demo_id}' && database ==`)
  writeFileSync(resolve(outDir,'../h52-accounts.rules'),pinned+readFileSync('firestore.onboarding.rules','utf8')+
    '    match /{document=**} { allow read, write: if false; }\n  }\n}\n')
}
console.log('Built only',viewer.origin,outDir)
