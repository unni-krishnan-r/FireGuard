import {doc, getDocFromServer, runTransaction, serverTimestamp, setDoc, type Firestore} from 'firebase/firestore'
import {getAuth, signOut} from 'firebase/auth'

const channels='fireguard-channels'
const path=(site:string)=>'/channels/'+site
const base=(site:string)=>'environments/operational/buildings/'+site
const subscription=(db:Firestore,site:string,uid:string)=>doc(db,base(site),'subscriptions',uid)

export async function disconnectBrowser(db:Firestore,site:string,uid:string) {
  const cache=await caches.open(channels)
  const local=await (await cache.match(path(site)))?.json()
  if (local?.uid!==uid) return
  await cache.delete(path(site))
  const ref=subscription(db,site,uid)
  await runTransaction(db,async tx=>{
    const saved=(await tx.get(ref)).data()
    if (!saved || saved.channel!==local.channel) return
    tx.delete(ref)
    if (local.verified)
      tx.delete(doc(db,base(site),'pushOwners',saved.fid))
  })
}

export async function logout(db:Firestore,site:string) {
  const auth=getAuth(db.app)
  const uid=auth.currentUser?.uid
  try {
    if (uid && 'caches' in window) {
      // A disconnected phone must still be able to log out.
      await Promise.race([disconnectBrowser(db,site,uid),new Promise(resolve=>setTimeout(resolve,3500))])
    }
  } catch { /* Remote cleanup may be unavailable after revocation. */ }
  finally {
    if ('caches' in window) {
      await caches.delete(channels).catch(()=>false)
      await caches.delete('fireguard-alerts').catch(()=>false)
    }
    if ('serviceWorker' in navigator) {
      await navigator.serviceWorker.getRegistration().then(async worker=>{
        for (const item of await worker?.getNotifications() ?? []) item.close()
      }).catch(()=>{})
    }
    await signOut(auth)
  }
}

// The worker sends only a random challenge to a candidate FID. A matching
// browser tab proves receipt to Firestore without exposing the challenge to readers.
export async function registerVerified(db:Firestore,site:string,uid:string,fid:string,automatic:boolean) {
  const auth=getAuth(db.app)
  const ref=subscription(db,site,uid)
  const owner=doc(db,base(site),'pushOwners',fid)
  const cache=await caches.open(channels)
  const previous=await (await cache.match(path(site)))?.json()
  const active=()=>auth.currentUser?.uid===uid && Notification.permission==='granted'
  if (!active()) throw Error()
  if (automatic) {
    if (previous?.uid!==uid) return false
    const saved=(await getDocFromServer(ref)).data()
    if (!saved || saved.channel!==previous.channel) {
      await cache.delete(path(site))
      return false
    }
    if (saved.fid===fid) {
      const binding=(await getDocFromServer(owner)).data()
      if (!binding || binding.channel!==saved.channel || binding.uid!==uid || !saved.updated.isEqual(binding.updated)) return false
      if (!previous.verified && active() && (await (await cache.match(path(site)))?.json())?.channel===saved.channel)
        await cache.put(path(site),new Response(JSON.stringify({uid,channel:saved.channel,verified:true})))
      return active()
    }
  }

  const channel=crypto.randomUUID().replace(/-/g,'')
  const pending={channel,uid}
  const controller=new AbortController()
  let timer:number|undefined
  const proof=new Promise<string|undefined>(resolve=>{
    timer=window.setTimeout(()=>resolve(undefined),65000)
    navigator.serviceWorker.addEventListener('message',event=>{
      const data=event.data
      if (data?.mode==='verify' && data.channel===channel && /^[a-f0-9]{48}$/.test(data.proof))
        resolve(data.proof)
    },{signal:controller.signal})
  })
  try {
    if (!active()) throw Error()
    await cache.put(path(site),new Response(JSON.stringify(pending)))
    if (!active()) throw Error()
    await setDoc(ref,{fid,channel,updated:serverTimestamp()})
    const received=await proof
    if (!received || !active()) return false
    await runTransaction(db,async tx=>{
      const saved=(await tx.get(ref)).data()
      if (!active() || saved?.channel!==channel || saved.fid!==fid) throw Error()
      tx.set(owner,{uid,channel,proof:received,updated:saved.updated})
      tx.delete(doc(db,base(site),'pushChallenges',uid))
    })
    if (active() && (await (await cache.match(path(site)))?.json())?.channel===channel)
      await cache.put(path(site),new Response(JSON.stringify({...pending,verified:true})))
    return active()
  } finally {
    controller.abort()
    clearTimeout(timer)
  }
}
