import {test} from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import {readFileSync} from 'node:fs'

test('background worker scopes notifications, suppresses duplicates and labels drills',async()=>{
  const handlers={}, displayed=[], stores=new Map()
  const caches={open:async name=>{
    if(!stores.has(name)) stores.set(name,new Map())
    const db=stores.get(name)
    return {match:async key=>db.get(key)?.clone(),put:async(k,v)=>db.set(k,v),keys:async()=>[...db.keys()],delete:async k=>db.delete(k)}
  }}
  const probes=[], opened=[]
  const self={addEventListener:(type,fn)=>{handlers[type]=fn},
    clients:{matchAll:async()=>[{postMessage:d=>probes.push(d)}],openWindow:async url=>opened.push(url)},
    registration:{showNotification:async(title,options)=>displayed.push({title,...options})}}
  vm.runInNewContext(readFileSync('public/fireguard-sw.js','utf8'),{caches,self,Response})
  const data={incident:'d'.repeat(24),room:'B1-F1-R101',at:String(Date.now()),mode:'test',
    site:'North',severity:'WARNING',channel:'a'.repeat(32)}
  const send=async patch=>{
    let wait
    handlers.push({waitUntil:p=>{wait=p},data:{json:()=>({data:{...data,...patch}})}})
    await wait
  }
  await send({})
  await send({mode:'verify',proof:'bad'})
  await send({mode:'verify',proof:'e'.repeat(48)})
  assert.equal(probes.length,1)
  assert.deepEqual(Object.keys(probes[0]).sort(),['channel','mode','proof'])
  const channels=await caches.open('fireguard-channels')
  await channels.put('/channels/North',new Response(JSON.stringify({channel:data.channel})))
  await send({site:'South'})
  await send({channel:'b'.repeat(32)})
  await send({at:String(Date.now()-301000)})
  assert.equal(displayed.length,0)
  await Promise.all([send({}),send({})])
  assert.equal(displayed.length,1)
  assert.match(displayed[0].title,/SIMULATION/)
  assert.match(displayed[0].body,/North.*Building 1.*Floor 1.*Room 101/)
  await send({mode:'live'})
  assert.equal(displayed.length,1)
  await channels.put('/channels/North',new Response(JSON.stringify({channel:data.channel,verified:true})))
  await send({mode:'live',severity:'CRITICAL'})
  await send({mode:'live'})
  assert.equal(displayed.length,2)
  assert.doesNotMatch(displayed[1].title,/SIMULATION/)
  assert.match(displayed[1].body,/Fire unconfirmed/)
  assert.match(displayed[1].title,/FireGuard.*CRITICAL/)
  for(const item of displayed) {
    let clicked
    handlers.notificationclick({notification:{...item,close(){}},waitUntil:p=>{clicked=p}})
    await clicked
  }
  assert.match(opened[0],/testPush=1/)
  assert.equal(opened[1],'/?mode=operational&buildings=1&site=North#incident=B1-F1-R101_'+data.incident)
  await channels.delete('/channels/North')
  await send({incident:'f'.repeat(24)})
  assert.equal(displayed.length,2)
})
