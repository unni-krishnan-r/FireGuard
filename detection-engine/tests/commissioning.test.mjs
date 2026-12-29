import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {approvedViewer,assignedRecipient} from '../../src/commissioning.ts'
import {sessions,decodeReceipt,validRegistry,matches,statusState} from '../../src/receipts.ts'

const demo=sessions[0]
const destination='fg-example/asia-south1'
const binding={...demo.binding,environment:'operational',destination}
const session={...demo,binding,stream:'1234567890abcdef'}
const origin='https://viewer.example.invalid'
const options={enabled:true,origin,session,projectId:'fg-example',location:'asia-south1',
  appId:'1:10000:web:abc',apiKey:'AIza'+'x'.repeat(35)}

test('operational notification labels require an assigned room and scoped verified reader',()=>{
  const operational = {...session,fg3:true}
  const room = session.rooms[0]
  const claims = {email_verified:true,firebase:{sign_in_provider:'password'},fireguard_reader:true,
    fireguard_stream:session.stream,fireguard_session:binding.demo_id,fireguard_alert_room:room,
    fireguard_alert_role:'user'}
  for (const role of ['user','officer'])
    assert.deepEqual(assignedRecipient(operational,{...claims,fireguard_alert_role:role}),{room,role})
  for (const key of Object.keys(claims))
    assert.equal(assignedRecipient(operational,{...claims,[key]:undefined}),undefined)
  assert.equal(assignedRecipient(operational,{...claims,fireguard_alert_role:'admin'}),undefined)
  assert.equal(assignedRecipient(operational,{...claims,fireguard_alert_room:'B9-F9-R9'}),undefined)
  assert.equal(assignedRecipient({...demo,fg3:true},claims),undefined)
})

test('disabled and mismatched operational configuration cannot select a project',()=>{
  assert.equal(approvedViewer(undefined,origin),null)
  for(const patch of [{enabled:false},{projectId:'demo-fg-example'},{location:'asia-south2'},
                      {appId:'missing'},{apiKey:''},{session:demo},{origin:'https://other.invalid'}])
    assert.equal(approvedViewer({...options,...patch},origin),null)
  assert.equal(approvedViewer({...options,origin:'http://viewer.example.invalid'},'http://viewer.example.invalid'),null)
})

test('approved public configuration is scoped and isolated from emulator session',()=>{
  const result=approvedViewer({...options,ignored:'extra'},origin)
  assert.equal(result.options.projectId,'fg-example')
  assert(!JSON.stringify(result).includes('extra'))
  assert(validRegistry([session],'operational'))
  assert(!validRegistry([session]))
  assert(!matches(session,demo.binding))
  assert(!matches(demo,binding))
  assert(!matches(session,{...binding,destination:'fg-example/asia-south2'}))
})

test('serial provenance required for operational viewer',async()=>{
  const id='c'.repeat(64)
  const envelope={schema:'fireguard.proposal.v1',kind:'telemetry',payload:{fields:{}},
    at_s:1,stream:session.stream,room:session.rooms[0],idempotency_key:id,synthetic:false,
    notice:'SERIAL INPUT / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY'}
  const receipt=changes=>{
    const body=JSON.stringify({...envelope,...changes})
    return {body,checksum:createHash('sha256').update(body).digest('hex')}
  }
  assert.equal((await decodeReceipt(session,id,receipt({}))).at,1)
  const verified=approvedViewer({...options,session:{...session,fg3:true}},origin).registration
  assert.equal(verified.fg3,true)
  const payload={sequence:3,fields:{mq2_adc:{quality:'valid',value:414}},
    fg3:{verified_ms:10000, stale_ms:6000, health:'STARTUP', severity:'UNKNOWN',
      incident:null, recovery:'none', faults:[]}}
  assert.equal((await decodeReceipt(verified,id,receipt({payload}))).mq2,414)
  await assert.rejects(decodeReceipt(verified,id,receipt({})))
  await assert.rejects(decodeReceipt(verified,id,receipt({payload,synthetic:true})))
  await assert.rejects(decodeReceipt(session,id,receipt({payload})))
  const wireless={...verified,rooms:[session.rooms[0]],binding:{...binding,
    nodes:{[session.rooms[0]]:binding.nodes[session.rooms[0]]},relay:'fg-example-default-rtdb.firebaseio.com'}}
  const pinned=approvedViewer({...options,session:wireless},origin).registration
  assert.equal(pinned.binding.relay,wireless.binding.relay)
  assert(!matches(pinned,verified.binding))
  const notice='FG3 GATEWAY / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY'
  await assert.rejects(decodeReceipt(pinned,id,receipt({payload,notice})))
  for(const transport of ['rtdb','usb']){
    const event=receipt({notice,payload:{...payload,fg3:{...payload.fg3,transport,publication_ms:20000}}})
    const reading=await decodeReceipt(pinned,id,event)
    assert.equal(reading.verified.transport,transport)
    assert.equal(reading.verified.publicationMs,transport==='rtdb'?20000:undefined)
    assert.equal(reading.verified.staleMs,6000)
    await assert.rejects(decodeReceipt(verified,id,event))
  }
  await assert.rejects(decodeReceipt(session,id,receipt({synthetic:true})))
  await assert.rejects(decodeReceipt(session,id,receipt({notice:'RECORDED REPLAY'})))
})

test('last current status expires after suspended publication',()=>{
  const old={binding,schema:'fireguard.status.v1',updated_ms:1000,expires_ms:36000,
    pending:0,deferred:0,dead:0,detection:'healthy',sync:'healthy',acquisition:'healthy',storage:'healthy'}
  assert.equal(statusState(session,old,true,35999),'Current')
  assert.equal(statusState(session,old,true,36000),'Expired')
  assert.equal(statusState(demo,old,true,35000),'Unavailable')
})
