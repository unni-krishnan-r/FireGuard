// No pre-provisioning. Fetch only the emulator's outgoing email links.
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {chromium} from 'playwright-core'
import {build,preview} from 'vite'
import {initializeApp,deleteApp} from 'firebase/app'
import {connectAuthEmulator,getAuth,signInWithEmailAndPassword} from 'firebase/auth'
import {collection,connectFirestoreEmulator,doc,getDocFromServer,getDocsFromServer,getFirestore,
  serverTimestamp,setDoc,setLogLevel,terminate,writeBatch} from 'firebase/firestore'

const projectId='demo-fireguard-local'
assert.equal(process.env.GCLOUD_PROJECT,projectId)
assert.equal(process.env.FIRESTORE_EMULATOR_HOST,'127.0.0.1:8080')
assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST,'127.0.0.1:9099')
const options={build:{outDir:'detection-engine/generated/account-check'},logLevel:'error'}
await build(options)
const server=await preview({...options,preview:{port:0,host:'127.0.0.1'}})
const home=server.resolvedUrls.local[0]+'?mode=emulator&accounts=1'
const browser=await chromium.launch({channel:'chrome',headless:true,
  args:['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']})
const ctx=await browser.newContext({viewport:{width:360,height:740},isMobile:true,hasTouch:true})
const page=await ctx.newPage()
// Keep the permission test local to the harness, without a system tray notification.
await page.addInitScript(()=>{
  ServiceWorkerRegistration.prototype.showNotification=async function(title) {
    if(title!=='FireGuard notification test') throw Error('Unexpected notification')
    window.testNotification=true
  }
})
await page.route(/^https:/,route=>route.abort())
page.setDefaultTimeout(10000)
const errors=[]
page.on('pageerror',err=>errors.push(err.message))
const button=name=>page.getByRole('button',{name,exact:true}).tap()
const fill=(name,value)=>page.locator('input[name="'+name+'"]').fill(value)
const see=text=>page.getByText(text,{exact:false}).first().waitFor()
const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
const password='onlytext'
const [owner,guest,other]=['owner','guest','other'].map(n=>n+'-'+randomUUID()+'@example.com')
const app=initializeApp({projectId,apiKey:'demo-only'})
const auth=getAuth(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
const db=getFirestore(app)
connectFirestoreEmulator(db,'127.0.0.1',8080)
setLogLevel('silent')
const root='environments/operational/'
const memberships=uid=>collection(db,root+'accounts/'+uid+'/memberships')
const denied=p=>assert.rejects(p,e=>e.code==='permission-denied')
const identify=async email=>(await signInWithEmailAndPassword(auth,email,password)).user.uid

async function emailAction(email,mode) {
  const {oobCodes}=await (await fetch('http://127.0.0.1:9099/emulator/v1/projects/'+projectId+'/oobCodes')).json()
  const item=oobCodes.find(o=>o.email===email && new URL(o.oobLink).searchParams.get('mode')===mode)
  assert.ok(item,mode+' link missing')
  await page.goto(home+'&action='+mode+'&oobCode='+encodeURIComponent(item.oobCode))
}
async function signup(email,name) {
  await button('Sign up')
  await fill('name',name)
  await fill('email',email)
  if (name==='First Owner') {
    await fill('password','short')
    await fill('confirmation','short')
    await button('Show password')
    assert.equal(await page.locator('#password').getAttribute('type'),'text')
    await button('Hide password')
    await button('Sign up')
    await see('Use at least 8 characters for your password')
    await fill('password',password)
    await button('Sign up')
    await see('Passwords do not match')
    await fits()
  }
  await fill('password',password)
  await fill('confirmation',password)
  await button('Sign up')
}
async function verify(email) {
  await see('Verification email sent')
  await fits()
  await emailAction(email,'verifyEmail')
  await button('Verify email')
  await see('My buildings')
  await see('Create a building you manage')
}
async function login(email,secret) {
  await fill('email',email)
  await fill('password',secret)
  await button('Log in')
}
async function join(value) {
  await button('Join building')
  await fill('value',value)
  await button('Accept invitation')
}

try {
  await page.goto(home)
  await signup(owner,'First Owner')
  await see('Check your email')
  const ownerId=await identify(owner)
  await denied(getDocsFromServer(memberships(ownerId)))
  await verify(owner)
  await see('First Owner')
  await button('Create building')
  await fill('value','North Hall')
  await button('Create')
  await see('You own this building')
  await button('Invite occupant')
  await fill('value',guest)
  await button('Create invitation')
  const code=await page.locator('.invite-code').innerText()
  await fits()
  await identify(owner)
  const site=(await getDocsFromServer(memberships(ownerId))).docs[0].id
  await page.reload()
  await see('North Hall')
  await fits()
  await ctx.grantPermissions(['notifications'])
  await button('Test notifications')
  await see('Permission granted. Local test sent')
  assert.equal(await page.evaluate(()=>window.testNotification),true)
  const cdp=await ctx.newCDPSession(page)
  await cdp.send('Browser.setPermission',{permission:{name:'notifications'},setting:'denied',origin:new URL(home).origin,
    browserContextId:(await cdp.send('Target.getTargetInfo')).targetInfo.browserContextId})
  await button('Test notifications')
  await see('Notifications are blocked')
  await button('Log out')
  await page.getByRole('button',{name:'Sign up',exact:true}).waitFor()
  await page.reload()
  await signup(owner,'Duplicate')
  await see('already registered')
  await button('Back to log in')
  await login(owner,'incorrect')
  await see('Incorrect email or password')
  console.log('PASS registration, validation, email verification, building creation, persistence, permission grant/deny, logout, duplicate and invalid login')
  await signup(other,'Uninvited Person')
  await verify(other)
  await join(code)
  await see('This invitation is invalid')
  await join(site)
  await see('Paste the full')
  const otherId=await identify(other)
  const building=doc(db,root+'userBuildings',site)
  await denied(getDocFromServer(building))
  await denied(getDocsFromServer(memberships(ownerId)))
  await denied(getDocFromServer(doc(db,root+'invitations',code)))
  await denied(getDocsFromServer(collection(db,root+'invitations')))
  const forged=doc(memberships(otherId),site)
  for (const role of ['occupant','officer','owner']) await denied(setDoc(forged,{name:'North Hall',role}))
  await denied(setDoc(doc(db,root+'buildings/'+site+'/members/'+otherId),{role:'owner'}))
  await denied(setDoc(doc(db,root+'invitations','a'.repeat(32)),{site,name:'North Hall',email:other,createdAt:serverTimestamp()}))
  await button('Log out')
  await signup(guest,'New Occupant')
  await verify(guest)
  const guestId=await identify(guest)
  const target=doc(memberships(guestId),site)
  await denied(setDoc(target,{role:'occupant',name:'North Hall',code}))
  const batch=writeBatch(db)
  batch.set(target,{role:'officer',name:'North Hall',code})
  batch.delete(doc(db,root+'invitations',code))
  await denied(batch.commit())
  await join(code)
  await see('You joined as an occupant')
  assert.equal(await page.getByText('Invite occupant').count(),0)
  assert.equal((await getDocFromServer(building)).get('name'),'North Hall')
  await denied(setDoc(target,{role:'officer',name:'North Hall'}))
  await join(code)
  await see('This invitation is invalid')
  await button('Log out')
  await login(guest,password)
  await see('North Hall')
  await button('Log out')
  console.log('PASS wrong email, ID only, cross-account reads, forged membership/invite/officer, authorized join, replay denial, returning member')
  await button('Forgot password?')
  await fill('email',guest)
  await button('Send reset link')
  await see('reset link is on its way')
  await emailAction(guest,'resetPassword')
  await fill('password','newsecret')
  await fill('confirmation','newsecret')
  await button('Reset password')
  await see('Password reset. Log in')
  await login(guest,password)
  await see('Incorrect email or password')
  await login(guest,'newsecret')
  await see('North Hall')
  await fits()
  assert.deepEqual(errors,[])
  console.log('PASS password reset email link, old password denied, new login, mobile width and no uncaught page errors')
} catch(err) {
  console.error(errors,await page.locator('body').innerText())
  throw err
} finally {
  await browser.close()
  await server.close()
  await terminate(db)
  await deleteApp(app)
}
