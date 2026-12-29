// FCM data-only messages. No network fetches, cached credentials or imported scripts.
let chain = Promise.resolve()
self.addEventListener('push', event => {
  chain = chain.catch(() => {}).then(async () => {
    let d
    try { d = event.data?.json()?.data } catch { return }
    if (d?.mode==='verify' && /^[0-9a-f]{32}$/.test(d.channel) && /^[0-9a-f]{48}$/.test(d.proof)) {
      for (const client of await self.clients.matchAll({type:'window',includeUncontrolled:true}))
        client.postMessage({mode:'verify',channel:d.channel,proof:d.proof})
      return
    }
    if (!d || !/^[\w-]{1,48}$/.test(d.site) || !/^B\d+-F\d+-R\d+$/.test(d.room) || d.room.length>15 ||
        !/^[0-9a-f]{24}$/.test(d.incident) || !['WARNING','CRITICAL'].includes(d.severity) ||
        !['test','live'].includes(d.mode) || !/^[0-9a-f]{32}$/.test(d.channel) ||
        !/^\d{13}$/.test(d.at) || Date.now()-Number(d.at)>300000 || Number(d.at)>Date.now()+2000) return
    const channels = await caches.open('fireguard-channels')
    const local = await (await channels.match('/channels/'+d.site))?.json()
    if (local?.channel !== d.channel || (d.mode==='live' && !local.verified)) return
    const tag = [d.mode,d.site,d.room,d.incident,d.channel].join('-')
    const seen = await caches.open('fireguard-alerts')
    if (await seen.match('/seen/'+tag)) return
    const [,building,floor,room]=/^B(\d+)-F(\d+)-R(\d+)$/.exec(d.room)
    const location=d.site+' · Building '+building+' · Floor '+floor+' · Room '+room
    await self.registration.showNotification((d.mode==='test'?'SIMULATION · ':'')+'FireGuard · '+d.severity,{
      body: location+'\n'+(d.mode==='live'?'Detector alert. Fire unconfirmed.':'Practice alert only.')+
        ' Tap for incident details. '+new Date(Number(d.at)).toLocaleTimeString(),
      tag, data:{site:d.site,mode:d.mode,incident:d.room+'_'+d.incident}
    })
    await seen.put('/seen/'+tag,new Response(d.at))
    for (const key of await seen.keys()) {
      if (Number(await (await seen.match(key)).text()) < Date.now()-600000) await seen.delete(key)
    }
  })
  event.waitUntil(chain)
})
self.addEventListener('notificationclick', event => {
  event.notification.close()
  if (event.notification.tag==='permission-test') return
  const {site,mode,incident}=event.notification.data || {}
  if (!/^[\w-]{1,48}$/.test(site) || !['live','test'].includes(mode)) return
  const target=/^B\d+-F\d+-R\d+_[0-9a-f]{24}$/.test(incident)?'#incident='+incident:''
  event.waitUntil(self.clients.openWindow('/?mode=operational&buildings=1&site='+encodeURIComponent(site)+
    (mode==='test'?'&testPush=1':'')+target))
})
