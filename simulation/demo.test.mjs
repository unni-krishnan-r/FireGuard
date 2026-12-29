import assert from 'node:assert/strict'
import test from 'node:test'
import { classroom } from './demo.mjs'
import { registry } from './registry.mjs'
import { client } from './fixtures.mjs'

test('classroom accounts start with six live devices and isolated assignments', async t=>{
  const store=registry()
  t.after(()=>store.close())
  for(const [login,password] of Object.entries(await classroom(store))){
    const {key}=await store.request(null,{action:'login',login,password})
    const call=client(store,key)
    const {buildings}=await call('view')
    assert.equal(buildings.length,login==='demo-owner'?2:1)
    for(const b of buildings){
      const data=await call('view',b.id)
      assert.equal(b.role,login.slice(5))
      assert.equal(data.devices.length,3)
      assert(data.devices.every(device=>device.online))
      if(b.role!=='owner')assert.equal(b.name,b.role==='officer'?'North Hall':'South Hall')
    }
  }
})
