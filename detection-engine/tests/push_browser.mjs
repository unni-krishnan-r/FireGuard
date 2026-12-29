import {chromium} from 'playwright-core'
import {createInterface} from 'node:readline'
import {build,preview} from 'vite'
import {mkdirSync,writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import assert from 'node:assert/strict'

assert.equal(process.env.GCLOUD_PROJECT,'demo-fireguard-local')
assert.equal(process.env.FIRESTORE_EMULATOR_HOST,'127.0.0.1:8080')
assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST,'127.0.0.1:9099')
const input=createInterface({input:process.stdin})[Symbol.asyncIterator]()
const read=async()=>JSON.parse((await input.next()).value)
const password=await read()
const root=resolve('detection-engine/generated/push-fixture')
mkdirSync(root,{recursive:true})
writeFileSync(root+'/index.html','<meta name="viewport" content="width=device-width"><div id="app"></div><script type="module" src="/fixture.jsx"></script>')
writeFileSync(root+'/fixture.jsx',`
import React from 'react'
import {createRoot} from 'react-dom/client'
import {initializeApp} from 'firebase/app'
import {getAuth,connectAuthEmulator} from 'firebase/auth'
import {getFirestore,connectFirestoreEmulator,doc,getDocFromServer,setDoc,writeBatch,serverTimestamp} from 'firebase/firestore'
import Account from '../../../src/Account'
import {disconnectBrowser} from '../../../src/pushRegistration'
const app=initializeApp({projectId:'demo-fireguard-local',apiKey:'demo-only',appId:'1:123:web:abc',messagingSenderId:'123'})
const auth=getAuth(app),db=getFirestore(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
connectFirestoreEmulator(db,'127.0.0.1',8080)
window.fixture={auth,db,doc,getDocFromServer,setDoc,writeBatch,serverTimestamp,disconnectBrowser}
createRoot(document.getElementById('app')).render(<Account auth={auth} db={db} session={{site:'North'}} vapidKey={'B'+'x'.repeat(86)}/>)
`)
const opts={root,publicDir:resolve('public'),configFile:false,logLevel:'error',
  esbuild:{jsx:'automatic'}}
await build(opts)
const server=await preview({...opts,preview:{host:'127.0.0.1',port:0}})
const browser=await chromium.launch({channel:'chrome',headless:true,
  args:['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']})
const context=await browser.newContext({isMobile:true,hasTouch:true,permissions:['notifications'],viewport:{width:360,height:740}})
const page=await context.newPage()
page.setDefaultTimeout(16000)
// Exercise the installed Messaging SDK. Replace browser transport and both
// Google endpoints locally. No real push subscription or provider request.
await page.addInitScript(()=>{
  PushManager.prototype.getSubscription=async()=>null
  PushManager.prototype.subscribe=async options=>{
    if(!options.userVisibleOnly || options.applicationServerKey.length!==65) throw Error('Invalid Web Push settings')
    return {endpoint:'https://fixture.invalid/mock',getKey:()=>new Uint8Array(16).buffer}
  }
})
let fid,registrations=0
await context.route(/^https:/,async route=>{
  const req=route.request()
  const base='/v1/projects/demo-fireguard-local/'
  if(req.method()==='POST' && req.url()==='https://firebaseinstallations.googleapis.com'+base+'installations') {
    fid=req.postDataJSON().fid
    return route.fulfill({json:{fid,refreshToken:'fixture',authToken:{token:'fixture',expiresIn:'7200s'}}})
  }
  if(req.method()==='POST' && req.url()==='https://fcmregistrations.googleapis.com'+base+'registrations') {
    const {web}=req.postDataJSON()
    if(!fid || web.applicationPubKey!=='B'+'x'.repeat(86) || web.endpoint!=='https://fixture.invalid/mock')
      return route.abort()
    registrations++
    return route.fulfill({json:{name:'projects/demo-fireguard-local/registrations/'+fid}})
  }
  return route.abort()
})
page.on('pageerror',e=>console.error(e.message))
try {
  await page.goto(server.resolvedUrls.local[0]+'?mode=emulator&accounts=1')
  await page.getByText('Sign up').tap()
  await page.fill('[name=name]','New recipient')
  await page.fill('[name=email]','assigned@example.invalid')
  await page.fill('[name=password]',password)
  await page.fill('[name=confirmation]',password)
  await page.getByRole('button',{name:'Sign up'}).tap()
  await page.getByText('Verification email sent.').waitFor()
  console.log('new-user')
  assert.equal(await read(),'verified')
  await page.getByText('I’ve verified my email').tap()
  await page.getByText('Create building',{exact:true}).waitFor()
  assert.equal(await page.getByText('Monitored building and alerts').count(),0)
  assert.ok(await page.evaluate(async()=>{
    const {db,auth,doc,setDoc,serverTimestamp}=window.fixture
    try {
      await setDoc(doc(db,'environments/operational/buildings/North/subscriptions/'+auth.currentUser.uid),
        {fid:'c'+'X'.repeat(21),channel:'a'.repeat(32),updated:serverTimestamp()})
      return false
    } catch(e) {return e.code==='permission-denied'}
  }))
  await page.getByText('Log out').tap()
  console.log('no-grant')
  assert.equal(await read(),'assigned')
  await page.fill('[name=email]','assigned@example.invalid')
  await page.fill('[name=password]',password)
  await page.getByText('Log in',{exact:true}).last().tap()
  await page.getByRole('link',{name:'Monitored building and alerts'}).tap()
  assert.equal(registrations,0)
  await page.getByText('Enable notifications').tap()
  await page.getByText(/Verifying this browser/).waitFor()
  const installed=await page.evaluate(async()=>{
    const {auth,db,doc,getDocFromServer}=window.fixture
    const base='environments/operational/buildings/North/'
    const ref=doc(db,base+'subscriptions/'+auth.currentUser.uid)
    for(let i=0;i<100;i++) {
      const saved=await getDocFromServer(ref)
      if(saved.exists() && !saved.metadata.hasPendingWrites) return saved.data().fid
      await new Promise(resolve=>setTimeout(resolve,50))
    }
    throw Error('Missing confirmed subscription')
  })
  assert.equal(registrations,1)
  assert.equal(installed,fid)
  console.log('registered')
  const data=await read()
  const verify=async ({data,replay})=>{
    const {auth,db,doc,getDocFromServer,setDoc,writeBatch,serverTimestamp}=window.fixture
    const uid=auth.currentUser.uid, base='environments/operational/buildings/North/'
    const ref=p=>doc(db,base+p)
    const sub=(await getDocFromServer(ref('subscriptions/'+uid))).data()
    const denied=async p=>{try{await p;return false}catch(e){return e.code==='permission-denied'}}
    const challenge=ref('pushChallenges/'+uid)
    const attempt=(fid,proof)=>{
      const batch=writeBatch(db)
      batch.set(ref('pushOwners/'+fid),{uid,channel:sub.channel,updated:sub.updated,proof})
      batch.delete(challenge)
      return denied(batch.commit())
    }
    if(replay)return attempt(sub.fid,data.proof)
    return await denied(getDocFromServer(challenge)) &&
      await denied(setDoc(ref('subscriptions/other'),{...sub,updated:serverTimestamp()})) &&
      await denied(setDoc(doc(db,base.replace('North','South')+'subscriptions/'+uid),{...sub,updated:serverTimestamp()})) &&
      await attempt(sub.fid,'0'.repeat(48)) && await attempt('d'+'Y'.repeat(21),data.proof)
  }
  assert.ok(await page.evaluate(verify,{data}))
  await page.evaluate(data=>navigator.serviceWorker.dispatchEvent(new MessageEvent('message',{data})),data)
  await page.getByText('Push registered on this browser.').waitFor()
  assert.ok(await page.evaluate(verify,{data,replay:true}))
  const incident='B1-F1-R101_'+'c'.repeat(24)
  await page.goto(server.resolvedUrls.local[0]+'?mode=emulator&accounts=1&buildings=1&site=North#incident='+incident)
  await page.locator('[aria-label="Selected incident"]').getByText('North · B1-F1-R101 · WARNING').waitFor()
  await page.getByText('Push registered on this browser.').waitFor()
  assert.equal(registrations,1)
  assert.equal(await page.getByRole('button',{name:'Acknowledge',exact:true}).count(),0)
  assert.ok(await page.evaluate(async id=>{
    const {auth,db,doc,setDoc,serverTimestamp}=window.fixture
    const uid=auth.currentUser.uid
    const base='environments/operational/buildings/North/'
    for(const [path,row] of [['members/'+uid,{role:'officer'}],['acknowledgements/'+id,{uid,at:serverTimestamp()}]]) {
      try { await setDoc(doc(db,base+path),row);return false }
      catch(e){if(e.code!=='permission-denied')return false}
    }
    return true
  },incident))
  assert.ok(await page.evaluate(async()=>{
    const {db,auth,disconnectBrowser,doc,getDocFromServer}=window.fixture
    const uid=auth.currentUser.uid
    const cache=await caches.open('fireguard-channels')
    const key='/channels/North'
    const previous=await cache.match(key)
    const record=await previous.clone().json()
    await cache.put(key,new Response(JSON.stringify({...record,channel:'0'.repeat(32)})))
    await disconnectBrowser(db,'North',uid)
    const current=await getDocFromServer(doc(db,'environments/operational/buildings/North/subscriptions/'+uid))
    await cache.put(key,previous)
    return current.data().channel===record.channel && record.verified
  }))
  console.log('confirmed')
  assert.equal(await read(),'logout')
  await page.getByText('Log out').tap()
  await page.getByText('Sign up').waitFor()
  assert.equal(await page.evaluate(()=>caches.has('fireguard-channels')),false)
  console.log('logged-out')
} catch(e) {
  console.error(await page.locator('body').innerText())
  throw e
} finally {
  await browser.close()
  await server.close()
  process.stdin.destroy()
}
