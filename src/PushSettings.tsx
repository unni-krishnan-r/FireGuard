import {useEffect, useState} from 'react'
import {doc, runTransaction, serverTimestamp, setDoc, type Firestore} from 'firebase/firestore'
import {registerVerified,disconnectBrowser} from './pushRegistration'
import {getAuth} from 'firebase/auth'
import {Button} from './ui'

function permissionLabel() {
  if (!window.isSecureContext || !('Notification' in window) || !('serviceWorker' in navigator)) return 'Unavailable'
  return Notification.permission==='granted'?'Allowed':Notification.permission==='denied'?'Blocked':'Not requested'
}

function Permission() {
  const [,refresh]=useState(0)
  useEffect(()=>{
    const changed=()=>refresh(value=>value+1)
    window.addEventListener('focus',changed)
    return ()=>window.removeEventListener('focus',changed)
  },[])
  return <p>Browser permission · <strong>{permissionLabel()}</strong></p>
}

export function NotificationCheck({assigned}:{assigned:boolean}) {
  const supported=window.isSecureContext && 'Notification' in window && 'serviceWorker' in navigator
  const [status,setStatus]=useState(!supported?'Notifications are unavailable in this browser.':
    Notification.permission==='denied'?'Notifications are blocked. Allow them in your browser’s site settings.':
    'Check permission with a local test. This does not enable background alerts.')
  const [busy,setBusy]=useState(false)
  async function test() {
    setBusy(true)
    try {
      const permission=await Notification.requestPermission()
      if (permission!=='granted') return setStatus(permission==='denied'
        ?'Notifications are blocked. Allow them in your browser’s site settings.'
        :'Permission was dismissed. You can try again later.')
      await navigator.serviceWorker.register('/fireguard-sw.js')
      const worker=await navigator.serviceWorker.ready
      await worker.showNotification('FireGuard notification test',{body:'Permission granted. This is a local test only.',tag:'permission-test'})
      setStatus('Permission granted. Local test sent. This test does not change your subscription.')
    } catch {setStatus('Could not show a test notification. Check your browser and phone settings.')}
    finally {setBusy(false)}
  }
  return <section className="panel grid gap-3 p-5">
    <h2>Notifications</h2>
    <Permission/>
    <p>{assigned?'Manage background alerts under Monitored building and alerts.':
      'Background alerts unavailable. Your account needs an authorized monitored building. Creating or joining a personal building does not connect it to a detector.'}</p>
    <p role="status" className="muted">{status}</p>
    {supported && <Button disabled={busy} onClick={test}>Test notifications</Button>}
  </section>
}

export default function PushSettings({db,site,uid,vapidKey}:{
  db:Firestore; site:string; uid:string; vapidKey:string
}) {
  const [status,setStatus]=useState('Not subscribed on this browser.')
  const [registered,setRegistered]=useState(false)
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
        return setStatus(Notification.permission==='denied'?'Notifications are blocked. Allow them in site settings.':'Permission dismissed. Tap Enable notifications to try again.')
      const cache=await caches.open('fireguard-channels')
      const previous=await (await cache.match(path))?.json()
      if (automatic && previous?.uid!==uid) {
        setRegistered(false)
        return setStatus('Not subscribed on this browser.')
      }
      if (automatic && Notification.permission!=='granted') {
        setRegistered(false)
        await disconnectBrowser(db,site,uid)
        return setStatus('Notification permission is off.')
      }
      setStatus('Checking this browser…')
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
      if (db.app.options.projectId!=='fireguard-h52-7b4c91') {
        setStatus('Verifying this browser. Keep this page open for up to 65 seconds.')
        const verified=await registerVerified(db,site,uid,fid,automatic)
        setRegistered(verified)
        return setStatus(verified?'Push registered on this browser.':
          'Not verified. Check your connection and retry. The registration service must be running.')
      }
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
        setRegistered(true)
        return setStatus('Push registered on this browser.')
      }
      await setDoc(ref,{fid,channel,updated:serverTimestamp()})
      if (getAuth(db.app).currentUser?.uid!==uid) throw Error()
      await cache.put(path,new Response(JSON.stringify({uid,channel})))
      setRegistered(true)
      setStatus('Push registered on this browser.')
    } catch {
      setRegistered(false)
      setStatus('Registration could not be confirmed. Check permission and reconnect.')
    } finally { setBusy(false) }
  }
  useEffect(()=>{
    void register(true)
    const check=()=>{ if (permissionLabel()!=='Allowed') void register(true) }
    window.addEventListener('focus',check)
    return ()=>window.removeEventListener('focus',check)
  },[site,uid])
  async function disable() {
    setBusy(true)
    setRegistered(false)
    try {
      await disconnectBrowser(db,site,uid)
      setStatus('Push disabled on this browser for this building.')
    } catch { setStatus('Removal unconfirmed. Reconnect and retry.') }
    finally { setBusy(false) }
  }
  return <section className="panel p-4 grid gap-3" aria-label="Background notifications">
    <h2>Background notifications · {site}</h2>
    <Permission/>
    <p role="status">{status}</p>
    <p className="muted">One browser per account for this building. Alerts may appear on your lock screen. Registration alone does not confirm live delivery.</p>
    <div className="flex flex-wrap gap-3">
      <Button variant="primary" disabled={busy || registered || permissionLabel()==='Unavailable'} onClick={()=>register()}>Enable notifications</Button>
      <Button disabled={busy} onClick={disable}>Disable on this browser</Button>
    </div>
  </section>
}
