// FCM data-only messages. No network fetches, cached credentials or imported scripts.
let chain = Promise.resolve()
self.addEventListener('push', event => {
  chain = chain.catch(() => {}).then(async () => {
    const d = event.data?.json()?.data
    if (!d || !/^[\w-]{1,48}$/.test(d.site) || !/^B\d+-F\d+-R\d+$/.test(d.room) ||
        !/^[0-9a-f]{24}$/.test(d.incident) || !['WARNING','CRITICAL'].includes(d.severity) ||
        !['test','live'].includes(d.mode) || !/^[0-9a-f]{32}$/.test(d.channel) ||
        !/^\d{13}$/.test(d.at) || Date.now()-Number(d.at)>300000 || Number(d.at)>Date.now()+2000) return
    const channels = await caches.open('fireguard-channels')
    if ((await (await channels.match('/channels/'+d.site))?.json())?.channel !== d.channel) return
    const tag = [d.mode,d.site,d.room,d.incident].join('-')
    const seen = await caches.open('fireguard-alerts')
    if (await seen.match('/seen/'+tag)) return
    await self.registration.showNotification((d.mode==='test'?'SIMULATION · ':'')+'FireGuard · '+d.severity,{
      body: (d.mode==='live'?'Fire unconfirmed · ':'')+d.site+' · '+d.room+' · '+new Date(Number(d.at)).toLocaleString()+' · '+d.incident,
      tag, data:{site:d.site,mode:d.mode}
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
  const {site,mode}=event.notification.data
  event.waitUntil(self.clients.openWindow('/?mode=operational&buildings=1&site='+encodeURIComponent(site)+
    (mode==='test'?'&testPush=1':'')))
})
