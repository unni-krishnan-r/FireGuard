import { useEffect, useState } from 'react'
import { doc, onSnapshot, serverTimestamp, updateDoc } from 'firebase/firestore'
import type { DocumentData, DocumentReference, Firestore } from 'firebase/firestore'
import { Bell } from 'lucide-react'
import type { Session, Transition } from './receipts'
import { Button } from './ui'

type Role = 'user'|'officer'
type Props = {db:Firestore; uid:string; session:Session; incidents:Transition[]; connected:boolean}

// Ignore local optimistic changes. A delivery or acknowledgement must be server-confirmed.
function useConfirmed(db:Firestore, path:string|undefined) {
  const [snapshot,setSnapshot] = useState<{path:string; data?:DocumentData}>()
  useEffect(()=>{
    if (!path) return
    return onSnapshot(doc(db,path),{includeMetadataChanges:true},s=>{
      if (s.metadata.hasPendingWrites) return
      setSnapshot({path,data:s.metadata.fromCache ? undefined : s.data()})
    },()=>setSnapshot({path}))
  },[db,path])
  return snapshot?.path===path ? snapshot?.data : undefined
}

function Action({target,field,value,label}:{target:DocumentReference;field:string;value?:string;label:string}) {
  const [status,setStatus] = useState('')
  async function apply() {
    setStatus('Saving')
    try {
      await updateDoc(target,{[field]:value ?? serverTimestamp()})
      setStatus('')
    } catch { setStatus('Update unconfirmed. Check the session and retry.') }
  }
  return <div><Button variant="primary" disabled={status==='Saving'} onClick={apply}>{label}</Button>
    {status && <p role="status">{status}</p>}</div>
}

function Notification({db,path,role,incident,events}:{db:Firestore;path:string;role:Role;incident:string;events:Transition[]}) {
  const data = useConfirmed(db,path)
  const opening = events.find(e=>e.action==='open' && e.incident===incident)
  const latest = events.find(e=>e.incident===incident)
  const matched = data?.synthetic===true && opening && data.room===opening.room &&
    data.opened===opening.verifiedMs && latest && data.at===latest.at &&
    (latest.action==='close' ? data.resolved===latest.verifiedMs : data.severity===latest.severity && !data.resolved)
  const [failed,setFailed] = useState(false)
  const delivered = data?.[role+'Delivered']
  const pending = !!matched && !data?.resolved && !delivered
  useEffect(()=>{
    if (!pending) return
    // Runs after the notification has mounted in this authenticated app.
    updateDoc(doc(db,path),{[role+'Delivered']:serverTimestamp()}).catch(()=>setFailed(true))
  },[pending,db,path,role])
  if (!matched || !data) return <p role="status">Waiting for matching incident and notification receipts…</p>
  function progress(recipient:Role) {
    return data?.[recipient+'Acknowledged'] ? 'Acknowledged' : data?.[recipient+'Delivered'] ? 'Delivered' : 'Pending'
  }
  return <div className="mt-3 flex flex-wrap items-center justify-between gap-3" data-notification={incident}>
    <div className="break-all">
      <strong>Simulated · {data.room} · {data.severity} · {data.resolved ? 'Resolved' : 'Active'}</strong>
      <p>Incident {incident} · {new Date(data.opened).toISOString()}</p>
      {data.resolved && <p>Resolved · {new Date(data.resolved).toISOString()}</p>}
      <p role="status">User · {progress('user')} &nbsp; Officer · {progress('officer')}</p>
      {failed && pending && <p role="alert">Delivery unconfirmed. Reconnect to retry.</p>}
    </div>
    {!data.resolved && delivered && !data[role+'Acknowledged'] &&
      <Action target={doc(db,path)} field={role+'Acknowledged'} label="Acknowledge"/>}
  </div>
}

export default function Drill({db,uid,session,incidents,connected}:Props) {
  const base = 'environments/synthetic/streams/'+session.stream+'/sessions/'+session.binding.demo_id
  const path = base+'/drill/current'
  const control = useConfirmed(db,path)
  const role = control?.officer===uid ? 'officer' : control?.user===uid ? 'user' : undefined
  if (!connected || !control || !role || !session.rooms.includes(control.room))
    return <p className="panel mb-4 p-4" role="status">Test inbox unavailable · Waiting for confirmed session</p>
  const {stage,incident} = control
  return <section className="panel mb-4 p-4 text-sm" aria-label="Simulation inbox">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="flex items-center gap-2"><Bell size={18}/>Test {role} inbox · {control.room}</h2>
        <p className="muted">Synthetic drill · In-app delivery only · No emergency services contacted</p></div>
      {role==='officer' && stage==='ready' && <Action target={doc(db,path)} field="stage" value="requested" label="Simulate threat"/>}
      {role==='officer' && stage==='active' && <Action target={doc(db,path)} field="stage" value="clearing" label="End simulated threat"/>}
      {stage==='requested' && <p>Waiting for detection…</p>}
      {stage==='clearing' && <p>Waiting for verified recovery…</p>}
      {stage==='recovering' && <p>Confirming continuity…</p>}
    </div>
    {stage==='ready' && <p className="mt-2">The test officer can start a drill when both windows are open.</p>}
    {stage==='active' && <p className="mt-2">Acknowledge in both windows, then end the threat in the officer window.</p>}
    {incident && <Notification key={incident} db={db} role={role} path={base+'/drillAlerts/'+incident}
      incident={incident} events={incidents}/>}
  </section>
}
