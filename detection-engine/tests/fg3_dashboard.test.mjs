import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {sessions, indexed, project, verifiedFreshness, statusState, validRegistry, sensorHealth, measurementLabel} from '../../src/receipts.ts'

const session = sessions.find(s=>s.fg3)
const room = session.rooms[0]
const id = 'b'.repeat(64)
const fg3 = {verified_ms:10000, stale_ms:6000, health:'STARTUP', severity:'UNKNOWN',
  incident:null, recovery:'none', faults:[]}
const report = {schema:'fireguard.status.v1', binding:session.binding, updated_ms:10000, expires_ms:45000,
  detection:'healthy', acquisition:'degraded', storage:'healthy', sync:'healthy', pending:0, deferred:0, dead:0,
  fg3:Object.fromEntries(session.rooms.map(r=>[r,{coverage:'verified',review:false}]))}

function sample(verification, scope=session, fields={temperature_c:{quality:'valid',value:26}}) {
  const body = JSON.stringify({schema:'fireguard.proposal.v1', stream:scope.stream, synthetic:true,
    notice:'MOCK SERIAL / SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY',
    idempotency_key:id, room:scope.rooms[0], kind:'telemetry', at_s:2,
    payload:{sequence:1,fg3:verification,fields}})
  return indexed(scope,id,{body,checksum:createHash('sha256').update(body).digest('hex'),
    acquisition_id:scope.binding.acquisition_id,at:2,sample_room:scope.rooms[0]},'sample_room',scope.rooms[0])
}

test('authenticated partial channels keep numeric siblings and distinguish faults from age',async()=>{
  const reading=await sample({...fg3,health:'DEGRADED'},session,{
    temperature_c:{quality:'invalid',value:99},humidity_pct:{quality:'unavailable',value:null},
    mq2_adc:{quality:'valid',value:0},flame_adc:{quality:'valid',value:1805}})
  assert.equal(reading.temp,null)
  assert.equal(measurementLabel(reading,'temp','Receiving'),'Invalid')
  assert.equal(measurementLabel(reading,'humidity','Receiving'),'Unavailable')
  assert.equal(reading.mq2,0)
  assert.equal(measurementLabel(reading,'mq2','Receiving'),'Saturated')
  assert.equal(measurementLabel(reading,'optical','Stale'),'Stale')
  assert.equal(measurementLabel(reading,'optical','Disconnected'),'Last known')
  assert.equal(reading.optical,1805)
})

test('only an opted-in synthetic session accepts a verified projection',async()=>{
  assert(!validRegistry([{...session,binding:{...session.binding,environment:'operational'}}],'operational'))
  await assert.rejects(sample(fg3,sessions[0]))
  await assert.rejects(sample(undefined))
  for (const invalid of [{verified_ms:null},{verified_ms:-1},{faults:['untrusted']},{severity:'CRITICAL'},
      {stale_ms:0},{health:'OK'},{incident:id.slice(0,24)}])
    await assert.rejects(sample({...fg3,...invalid}))
  assert.equal(statusState(session,report,true,10000),'Current')
  assert.equal(statusState(session,{...report,fg3:{}},true,10000),'Unavailable')
})

test('restart during provisional recovery retains the active peak while requalifying',async()=>{
  const incident = id.slice(0,24)
  const held = {...fg3,incident,health:'RECOVERING',severity:'CRITICAL',recovery:'requalifying'}
  const last = await sample(held)
  const [first,other] = project(session,[last]).rooms
  assert.equal(first.active,incident)
  assert.equal(first.state.severity,'CRITICAL')
  assert.equal(first.state.caution,'Recovery pending confirmation')
  assert.equal(other.active,null)
  for (const invalid of [{recovery:'other'},{health:'HEALTHY'},{severity:'NORMAL',incident:null}])
    await assert.rejects(sample({...held,...invalid}))
})

test('verification time controls stale backlog, missing status, review and room silence',async()=>{
  const last = await sample(fg3)
  const {rooms} = project(session,[last])
  const state = rooms[0].state
  assert.equal(state.health,'STARTUP')
  assert.equal(last.temp,26)
  assert.equal(last.mq2,null)
  assert.equal(verifiedFreshness(rooms[1].last,undefined,10000,report),'Unavailable')
  assert.equal(verifiedFreshness(last,state,15999,report),'Receiving')
  assert.equal(verifiedFreshness(last,state,16000,report),'Stale')
  assert.equal(verifiedFreshness(last,state,10000,undefined),'Stale')
  assert.equal(verifiedFreshness(last,state,7000,report),'Clock error')
  assert.equal(verifiedFreshness(last,{...state,health:'OFFLINE'},10000,report),'Stale')
  assert.equal(verifiedFreshness(last,state,10000,{...report,acquisition:'disconnected'}),'Disconnected')
  assert.equal(verifiedFreshness(last,state,10000,{...report,fg3:{[room]:{review:true}}}),'Review required')
})

test('newest room decision survives reordered listeners and does not erase newer state',async()=>{
  const incident = id.slice(0,24)
  const hot = await sample({...fg3,severity:'CRITICAL',incident})
  const earlier = {room,kind:'health',health:'HEALTHY',severity:'NORMAL',incident:null,at:1,action:'state'}
  assert.equal(project(session,[hot,earlier]).rooms[0].active,incident)
  const close = {...earlier,kind:'incident',action:'close',incident,at:3}
  assert.equal(project(session,[close,hot]).rooms[0].active,null)
  assert.throws(()=>project(session,[hot,{...earlier,at:2}]),/Inconsistent/)
})

test('restored healthy receipts stay historical through disconnection and proof recovery',async()=>{
  const last = await sample({...fg3,health:'HEALTHY',severity:'NORMAL'})
  const state = project(session,[last]).rooms[0].state
  for (const coverage of ['unverified','disconnected','awaiting_proof','proof_expired','verified']) {
    const current = {...report,fg3:{[room]:{coverage,review:false}}}
    const fresh = verifiedFreshness(last,state,10001,current)
    assert.equal(sensorHealth(state.health,fresh!=='Receiving'),
      coverage==='verified'?'HEALTHY':'Last known · HEALTHY')
  }
  assert.equal(sensorHealth(state.health,verifiedFreshness(last,state,16000,report)!=='Receiving'),
    'Last known · HEALTHY')
})
