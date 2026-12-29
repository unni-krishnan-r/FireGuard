import {useEffect, useState} from 'react'
import {deleteDoc, doc, runTransaction, serverTimestamp, setDoc, type Firestore} from 'firebase/firestore'
import {getAuth} from 'firebase/auth'
import {Button} from './ui'

export default function PushSettings({db,site,uid,vapidKey}:{
  db:Firestore; site:string; uid:string; vapidKey:string
}) {
  const [status,setStatus]=useState('Push is opt-in. One browser per building and account.')
  const [busy,setBusy]=useState(false)
  const path='/channels/'+site
  const ref=doc(db,'environments/operational/buildings/'+site+'/subscriptions/'+uid)
  async function register(automatic=false) {
    if (busy) return
    setBusy(true)
    try {
      if (!window.isSecureContext || !('Notification' in window) || !('serviceWorker' in navigator))
        return setStatus('Browser push unavailable. Use a supported HTTPS browser.')
      if (!automatic && await Notification.requestPermission()!=='granted')
        return setStatus('Permission declined. Check browser settings.')
      const cache=await caches.open('fireguard-channels')
      const previous=await (await cache.match(path))?.json()
      if (automatic && (previous?.uid!==uid || Notification.permission!=='granted')) return
      const {getMessaging,register:registerDevice,onRegistered,isSupported}=await import('firebase/messaging')
      if (!await isSupported()) return setStatus('Browser push unsupported.')
      await navigator.serviceWorker.register('/fireguard-sw.js')
      const serviceWorkerRegistration=await navigator.serviceWorker.ready
      const messaging=getMessaging(db.app)
      let fid=''
      const unsubscribe=onRegistered(messaging,value=>{fid=value})
      try { await registerDevice(messaging,{vapidKey,serviceWorkerRegistration}) }
      finally { unsubscribe() }
      if (!fid || getAuth(db.app).currentUser?.uid!==uid) throw Error()
      const channel=automatic ? previous.channel : crypto.randomUUID().replace(/-/g,'')
      if (automatic) {
        const current=await runTransaction(db,async tx=>{
          const saved=(await tx.get(ref)).data()
          if (!saved || saved.channel!==channel) return false
          if (saved.fid!==fid) tx.set(ref,{fid,channel,updated:serverTimestamp()})
          return true
        })
        if (!current) {
          await cache.delete(path)
          return setStatus('This browser is no longer registered.')
        }
        return setStatus('Push registered on this browser.')
      }
      await setDoc(ref,{fid,channel,updated:serverTimestamp()})
      if (getAuth(db.app).currentUser?.uid!==uid) throw Error()
      await cache.put(path,new Response(JSON.stringify({uid,channel})))
      setStatus('Push registered on this browser.')
    } catch {
      setStatus('Registration could not be confirmed. Check permission and reconnect.')
    } finally { setBusy(false) }
  }
  useEffect(()=>{ void register(true) },[site,uid])
  async function disable() {
    setBusy(true)
    try {
      await (await caches.open('fireguard-channels')).delete(path)
      await deleteDoc(ref)
      setStatus('Push disabled for this account and building.')
    } catch { setStatus('Removal unconfirmed. Reconnect and retry.') }
    finally { setBusy(false) }
  }
  return <section className="panel p-4 flex gap-3 items-center flex-wrap">
    <Button disabled={busy} onClick={()=>register()}>Enable notifications</Button>
    <Button disabled={busy} onClick={disable}>Disable for building</Button>
    <span role="status">{status}</span>
  </section>
}
