import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {sessions,statusState,statusClock,indexed,project,maxEvents,pageSize,validRegistry,recoveryCaution} from '../../src/receipts.ts'

const session=sessions[0]

test('review, recovery and calibration use bounded caution labels',()=>{
  assert.match(recoveryCaution(['RECOVERY_PROVISIONAL'],'RECOVERING'),/pending/)
  assert.match(recoveryCaution(['RECOVERY_CORROBORATED'],'HEALTHY'),/guarded/)
  assert.match(recoveryCaution(['OPTICAL_POLARITY_UNKNOWN'],'DEGRADED'),/calibration/)
  assert.match(recoveryCaution(['INCIDENT_CONTINUED'],'HEALTHY'),/continues/)
  assert.equal(recoveryCaution(['arbitrary text'],'HEALTHY'),undefined)
})

test('inconsistent same-timestamp caution cannot silently win',()=>{
  const state={room:session.rooms[0],kind:'health',at:3,incident:'a',action:'health',severity:'CRITICAL',health:'RECOVERING'}
  assert.throws(()=>project(session,[state,{...state,caution:'Recovery uncertain'}]),/Ambiguous/)
})
const {binding}=session
const report={schema:'fireguard.status.v1',binding,updated_ms:5000,expires_ms:40000,
  acquisition:'unknown',detection:'healthy',storage:'healthy',sync:'disconnected',pending:0,deferred:12,dead:1}

test('status expires at the boundary and cannot be revived by stale cache',()=>{
  assert.equal(statusState(session,report,true,39999),'Current')
  assert.equal(statusState(session,report,true,40000),'Expired')
  assert.equal(statusState(session,report,false,30000),'Disconnected')
  assert.equal(statusState(session,report,false,45000),'Expired')
  assert.equal(statusState(session,report,true,1),'Unavailable')
  assert.equal(statusState(session,undefined,true,5000),'Unavailable')
})

test('expired status stays expired on wall-clock rollback and frozen wall time',()=>{
  let wall=5000, mono=0
  const now=statusClock(()=>wall,()=>mono)
  assert.equal(statusState(session,report,true,now()),'Current')
  mono=35001
  assert.equal(statusState(session,report,true,now()),'Expired')
  wall=5025
  mono+=500
  assert.equal(statusState(session,report,true,now()),'Expired')
  wall=80000
  assert.equal(now(),80000)
  wall=7000
  assert.equal(now(),80000)
})

test('reject mismatched status, unknown versions, health labels and bad counts',()=>{
  for(const bad of [{schema:'v2'},{pending:-1},{dead:1.2},{deferred:undefined},{sync:'fine'},{expires_ms:50000},
    ...[{environment:'operational'},{demo_id:'x'},{acquisition_id:'x'},{gateway:'x'},{nodes:{}}].map(p=>({binding:{...binding,...p}}))])
    assert.equal(statusState(session,{...report,...bad},true,5000),'Unavailable')
})

test('reject duplicate node assignments and duplicate acquisitions',()=>{
  const nodes={...binding.nodes,'B1-F1-R2':'RN1'}
  assert(!validRegistry([{...session,binding:{...binding,nodes}}]))
  assert(!validRegistry([session,{...sessions[1],binding:{...sessions[1].binding,acquisition_id:binding.acquisition_id}}]))
})

test('verify query fields against canonical receipt, room and acquisition',async()=>{
  const key='c'.repeat(64)
  const room=session.rooms[0]
  const body=JSON.stringify({schema:'fireguard.proposal.v1',stream:session.stream,synthetic:true,
    notice:'MOCK SERIAL / SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY',
    idempotency_key:key,kind:'telemetry',at_s:10800,room,payload:{fields:{}}})
  const data={body,checksum:createHash('sha256').update(body).digest('hex'),at:10800,
    acquisition_id:binding.acquisition_id,sample_room:room}
  assert.equal((await indexed(session,key,data,'sample_room',room)).at,10800)
  for(const patch of [{at:10801},{sample_room:'other'},{acquisition_id:'other'}])
    await assert.rejects(indexed(session,key,{...data,...patch},'sample_room',room))
  await assert.rejects(indexed(session,key,{...data,incident:true},'incident'))
})

test('latest state retains older active incident outside the incident page',()=>{
  const [a,b]=session.rooms
  const recent=Array.from({length:pageSize},(_,i)=>({kind:'incident',room:b,at:100+i,action:'close',incident:'closed'}))
  const state={kind:'health',room:a,at:10,severity:'CRITICAL',incident:'still-open',action:'health'}
  const full=[...recent,state,...session.rooms.flatMap(room=>Array.from({length:pageSize},(_,at)=>({kind:'telemetry',room,at})))]
  const result=project(session,full)
  assert(full.length<=maxEvents && maxEvents===243)
  assert.equal(result.rooms[0].active,'still-open')
  assert.equal(result.rooms[1].active,null)
})
