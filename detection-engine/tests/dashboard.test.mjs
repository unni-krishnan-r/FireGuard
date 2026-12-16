import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { sessions, validRegistry, project, decodeReceipt, freshness, maxEvents } from '../../src/receipts.ts'

const session = sessions[0]
const room = session.rooms[0]
const id = 'a'.repeat(64)
const digest = text => createHash('sha256').update(text).digest('hex')
function receipt(changes = {}) {
  const body = JSON.stringify({
    schema:'fireguard.proposal.v1', stream:session.stream, synthetic:true, idempotency_key:id,
    notice:'MOCK SERIAL / SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY',
    room, kind:'telemetry', at_s:4, payload:{fields:{
      temperature_c:{quality:'unavailable',value:0}, humidity_pct:{quality:'valid',value:0},
      mq2_adc:{quality:'valid',value:4096}, flame_adc:{quality:'valid',value:1850},
    }}, ...changes,
  })
  return {body, checksum:digest(body)}
}

test('distinct site/session/stream bindings with one to three exact room IDs', () => {
  assert(validRegistry(sessions))
  assert(!validRegistry([...sessions,session]))
  for (const rooms of [[],[room,room],['../x'],[...session.rooms,'B2-F2-R4']])
    assert(!validRegistry([{...session,rooms}]))
  assert.equal(digest(JSON.stringify(['mock-serial:batch-k',true])).slice(0,16),session.stream)
})

test('missing and out of range channels never become safe zero readings', async () => {
  const data = await decodeReceipt(session,id,receipt())
  assert.deepEqual(data,{kind:'telemetry',at:4,room,temp:null,humidity:0,mq2:null,optical:1850})
})

test('deny physical, replay, wrong stream, unknown room and wrong version', async () => {
  for (const bad of [{synthetic:false},{notice:'RECORDED REPLAY'},{stream:sessions[1].stream},
                     {room:'B1-F1-R9'},{schema:'next'},{at_s:-1}])
    await assert.rejects(decodeReceipt(session,id,receipt(bad)))
})

test('reject tampered body, key and checksum', async () => {
  await assert.rejects(decodeReceipt(session,id,{...receipt(),body:'{}'}))
  await assert.rejects(decodeReceipt(session,'b'.repeat(64),receipt()))
  await assert.rejects(decodeReceipt(session,id,{...receipt(),checksum:''}))
})

test('source order controls escalation and closure even with delayed receipts', async () => {
  async function transition(at_s,action,severity) {
    const payload = {at_s,room,action,severity,health:'STARTUP',incident_id:'b'.repeat(24),transition_id:'c'.repeat(24)}
    return decodeReceipt(session,id,receipt({kind:'incident',payload,at_s}))
  }
  const open = await transition(1,'open','WATCH')
  const critical = await transition(2,'escalate','CRITICAL')
  const close = await transition(3,'close','UNKNOWN')
  const result = project(session,[close,open,critical])
  assert.equal(project(session,[critical,open]).rooms[0].active,open.incident)
  assert.equal(result.rooms[0].active,null)
  assert.equal(result.rooms[0].state.severity,'UNKNOWN')
  assert.deepEqual(result.incidents.map(e=>e.action),['close','escalate','open'])
  assert.equal(result.rooms[1].last,undefined)
  assert.throws(()=>project(session,[open,{...critical,at:1}]))
})

test('ordered room history and fail closed on ambiguous or truncated data',async ()=>{
  const reading = await decodeReceipt(session,id,receipt())
  const earlier = {...reading,at:2}
  assert.deepEqual(project(session,[reading,earlier]).rooms[0].history,[earlier,reading])
  assert.throws(()=>project(session,[reading,reading]))
  assert.throws(()=>project(session,Array(maxEvents+1).fill(reading)))
})

test('freshness distinguishes restart, inactivity, missing data and disconnection',()=>{
  assert.equal(freshness(undefined,1,2,true,0),'Unavailable')
  assert.equal(freshness(4,undefined,2,true,0),'Age unknown')
  assert.equal(freshness(4,undefined,10000,true,0),'Stale')
  assert.equal(freshness(4,100,10001,true,0),'Receiving')
  assert.equal(freshness(4,100,10100,true,0),'Stale')
  assert.equal(freshness(4,100,101,false,0),'Stale')
})
