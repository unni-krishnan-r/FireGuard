import { useEffect, useState } from 'react'
import { collection, doc, limit, onSnapshot, orderBy, query, serverTimestamp, setDoc } from 'firebase/firestore'
import PushSettings from './PushSettings'
import type { Firestore, DocumentData } from 'firebase/firestore'
import { statusClock } from './receipts'
import { Button } from './ui'
import { fullDate } from './monitoring'

type Row = {
  id: string
  room: string
  severity: string
  verifiedMs: number
  action?: string
  health?: string
  expiresMs?: number
  fields?: string[]
  devices?: string
  publicationMs?: number
  recovery?: string
}
const labels = ['Temperature', 'Humidity', 'Gas ADC', 'Optical ADC']
const channels = ['temperature_c', 'humidity_pct', 'mq2_adc', 'flame_adc']
const now = statusClock()

function decode(site: string, series: string, id: string, data: DocumentData): Row {
  const { room, verifiedMs, severity, action, health, expiresMs, fields, incident } = data
  if (
    data.site !== site ||
    !/^B\d+-F\d+-R\d+$/.test(room) ||
    room.length > 15 ||
    !Number.isSafeInteger(verifiedMs) ||
    verifiedMs <= 0 ||
    verifiedMs > now() + 2000 ||
    !['UNKNOWN', 'NORMAL', 'WATCH', 'WARNING', 'CRITICAL'].includes(severity) ||
    !/^[0-9a-f]{64}$/.test(data.receipt)
  )
    throw Error('Invalid record')
  if (series === 'incidents') {
    if (
      data.kind !== 'incident' ||
      id !== room + '_' + incident ||
      !/^[a-f0-9]{24}$/.test(incident) ||
      !['open', 'escalate', 'close'].includes(action)
    )
      throw Error('Invalid incident')
    return { id, room, severity, verifiedMs, action }
  }
  if (
    data.kind !== 'telemetry' ||
    room !== id ||
    !Number.isSafeInteger(expiresMs) ||
    expiresMs <= verifiedMs ||
    typeof health !== 'string'
  )
    throw Error('Invalid room')
  const readings = channels.map((key, i) => {
    const { quality, value } = fields[key]
    if (quality !== 'valid') return quality === 'unavailable' ? 'Unavailable' : 'Invalid'
    if (
      !Number.isFinite(value) ||
      value < [-40, 0, 0, 0][i] ||
      value > [80, 100, 4095, 4095][i] ||
      (i > 1 && !Number.isInteger(value))
    )
      throw Error('Invalid sensor')
    const prefix=['TEMP','HUM','GAS','OPTICAL'][i]
    const faults=Array.isArray(data.faults)?data.faults:[]
    return String(value) + [' °C', '%', '', ''][i] +
      (faults.includes(prefix+'_STALE') ? ' · Stale' : '') +
      (faults.includes(prefix+'_STUCK') ? ' · Stuck' : '') +
      (i < 2 ? '' : (value === 0 || value === 4095 ? ' · Saturated' : '') + ' · Uncalibrated')
  })
  return { id, room, severity, verifiedMs, health, expiresMs, fields: readings,
    devices:[data.node,data.gateway].filter(v=>typeof v==='string').join(' → '),
    publicationMs: data.publicationMs===20000 ? 20000 : undefined,
    recovery: typeof data.recovery==='string' ? data.recovery : undefined }
}

// Deep links contain only a record selector. Render the current server state,
// even when the incident has closed or fallen outside the inbox query.
function LinkedIncident({db,site,id}:{db:Firestore;site:string;id:string}) {
  const [row,setRow]=useState<Row|null>()
  useEffect(()=>onSnapshot(doc(db,'environments/operational/buildings',site,'incidents',id),
    {includeMetadataChanges:true},snap=>{
      if (snap.metadata.fromCache || snap.metadata.hasPendingWrites) return setRow(undefined)
      try { setRow(snap.exists()?decode(site,'incidents',id,snap.data()):null) }
      catch { setRow(null) }
    },()=>setRow(null)),[db,site,id])
  return <section className="panel p-4" aria-label="Selected incident">
    <h2>Incident from notification</h2>
    {row ? <>
      <strong>{site} · {row.room} · {row.action==='close'?'Closed':row.severity}</strong>
      <p>Last recorded {fullDate(row.verifiedMs)}</p>
      <p className="muted">{row.id.slice(-24)}</p>
    </>:<p role="status">{row===null?'Incident unavailable.':'Checking current incident status…'}</p>}
  </section>
}

function Records({ db, site, uid, vapidKey }: { db: Firestore; site: string; uid: string; vapidKey?:string }) {
  const drill = db.app.options.projectId === 'fireguard-h52-7b4c91'
  const [acks,setAcks] = useState<string[]>([])
  const [received, setReceived] = useState<string[]>()
  const [notice,setNotice] = useState('')
  const receipts = collection(db, 'environments/operational/buildings', site, 'members', uid, 'receipts')
  async function confirmReceipt(id: string) {
    try {
      await setDoc(doc(receipts, id), { at: serverTimestamp() })
      setNotice('Personal receipt saved. Resolution requires a verified clear.')
    } catch {
      setNotice('Receipt unconfirmed. Check your connection and current incident status.')
    }
  }
  const acknowledgements = collection(db,'environments/operational/buildings/'+site+'/acknowledgements')
  async function acknowledge(id:string) {
    try {
      await setDoc(doc(acknowledgements,id),{uid,at:serverTimestamp()})
      setNotice('Acknowledgement recorded. Resolution requires a verified clear.')
    } catch { setNotice('Check connection and whether another officer already acknowledged.') }
  }
  const [records, setRecords] = useState<{ role: string; rooms: Row[]; incidents: Row[] }>()
  const [error, setError] = useState('')
  const [time, setTime] = useState(now)
  useEffect(() => {
    const base = 'environments/operational/buildings/' + site
    let role = '',
      stopped = false
    const rows: Record<string, Row[]> = {}
    const stops: (() => void)[] = []
    function fail() {
      if (stopped) return
      stopped = true
      stops.forEach((stop) => stop())
      setRecords(undefined)
      setError('Building unavailable. Check your assignment or reconnect.')
    }
    function update() {
      if (stopped) return
      setRecords(
        role && rows.rooms && rows.incidents ? { role, rooms: rows.rooms, incidents: rows.incidents } : undefined,
      )
    }
    const options = { includeMetadataChanges: true }
    stops.push(onSnapshot(query(receipts, orderBy('at', 'desc'), limit(60)), options,
      s => setReceived(s.metadata.fromCache || s.metadata.hasPendingWrites ? undefined : s.docs.map(d => d.id)),
      () => setNotice('Personal receipts unavailable.')))
    stops.push(onSnapshot(query(acknowledgements,orderBy('at','desc'),limit(60)), options,
      s=>setAcks(s.metadata.fromCache || s.metadata.hasPendingWrites ? [] : s.docs.map(d=>d.id)),
      ()=>setNotice('Acknowledgements unavailable.')))
    stops.push(
      onSnapshot(
        doc(db, base + '/members/' + uid),
        options,
        (s) => {
          role = s.metadata.fromCache || s.metadata.hasPendingWrites ? '' : s.data()?.role
          if (role !== '' && !['owner', 'occupant', 'officer'].includes(role)) return fail()
          update()
        },
        fail,
      ),
    )
    for (const series of ['rooms', 'incidents']) {
      const q = query(collection(db, base + '/' + series), orderBy('verifiedMs', 'desc'), limit(60))
      stops.push(
        onSnapshot(
          q,
          options,
          (s) => {
            if (stopped) return
            try {
              if (s.metadata.fromCache || s.metadata.hasPendingWrites) delete rows[series]
              else rows[series] = s.docs.map((d) => decode(site, series, d.id, d.data()))
              update()
            } catch {
              fail()
            }
          },
          fail,
        ),
      )
    }
    const timer = setInterval(() => setTime(now()), 1000)
    return () => {
      stopped = true
      stops.forEach((stop) => stop())
      clearInterval(timer)
    }
  }, [db, site, uid])
  if (!records) return <p role="status">{error || 'Waiting for confirmed building records…'}</p>
  const id = new URLSearchParams(location.hash.slice(1)).get('incident')
  const linked = new URLSearchParams(location.search).get('site')===site && id &&
    /^B\d+-F\d+-R\d+_[a-f0-9]{24}$/.test(id) && id.length<=40
  return (
    <div className="grid gap-5">
      {linked && <LinkedIncident db={db} site={site} id={id}/>}
      {vapidKey && <PushSettings db={db} site={site} uid={uid} vapidKey={vapidKey}/>}
      {!vapidKey && <p>Background push disabled for this build.</p>}
      {notice && <p role="status">{notice}</p>}
      <section className="grid gap-3" aria-label="Notification inbox">
      <h2>Notification inbox</h2>
      {!records.incidents.some(r => r.action !== 'close') && <p>No open alerts in recent records.</p>}
      {records.incidents.filter(r=>r.action!=='close').map(r=>(
        <section key={r.id} role="alert" className="panel p-4 text-alert">
          <strong>{r.severity} · {site} · {r.room}</strong>
          <p>{drill ? 'Simulated incident · No emergency dispatch' : 'Experimental detector alert · Fire unconfirmed. Check sensor faults and freshness.'}</p>
          <p>Last reported open · {fullDate(r.verifiedMs)} · {r.id.slice(-24)} {acks.includes(r.id) && ' · Acknowledged'}</p>
          {received?.includes(r.id) ? <p>Receipt confirmed by you</p> :
            <Button disabled={!received} onClick={() => confirmReceipt(r.id)}>Confirm receipt</Button>}
        </section>
      ))}
      </section>
      <section className="panel list-panel">
        <div className="panel-head">
          <div>
            <h2>
              {site} · {records.role}
            </h2>
            <p>{drill ? 'Test room · No physical sensors connected' : 'Last verified samples · Up to 60 rooms. Current coverage requires the session viewer.'}</p>
          </div>
        </div>
        {!records.rooms.length && <p className="list-row">No samples received.</p>}
        {records.rooms.map((r) => (
          <div key={r.id} className="list-row setup-row flex-wrap">
            <div>
              <strong>
                {r.room} · {r.severity}
              </strong>
              <p>
                {drill ? 'Simulation only' : time >= r.expiresMs! ? 'Stale · Connection unconfirmed' : 'Recent verified sample'} · {r.health} · {fullDate(r.verifiedMs)}
              </p>
              <p>{r.devices} {r.recovery && ' · Recovery ' + r.recovery.replace(/_/g,' ')}</p>
              {r.publicationMs && <p>Routine updates every 20 s · Last sample {Math.max(0,Math.floor((time-r.verifiedMs)/1000))} s ago</p>}
            </div>
            {r.fields!.map((value, i) => (
              <div key={labels[i]}>
                <p>{labels[i]}</p>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
        ))}
      </section>
      <section className="panel list-panel">
        <div className="panel-head">
          <div>
            <h2>Recent incidents</h2>
            <p>Latest recorded state for up to 60 incidents</p>
          </div>
        </div>
        {!records.incidents.length && <p className="list-row">No incident records received.</p>}
        {records.incidents.map((r) => (
          <div className="list-row setup-row flex-wrap" key={r.id}>
            <strong>
              {r.room} · {r.action === 'close' ? 'Closed' : r.severity}
            </strong>
            <p>{fullDate(r.verifiedMs)}</p>
            <p>{r.id.slice(-24)}</p>
            {received?.includes(r.id) && <span>Receipt confirmed by you</span>}
            {acks.includes(r.id) ? <span>Acknowledged</span> :
              r.action!=='close' && records.role!=='occupant' && <Button onClick={()=>acknowledge(r.id)}>Acknowledge</Button>}
          </div>
        ))}
      </section>
    </div>
  )
}

export default function BuildingRecords({ db, uid, vapidKey, assignedSite }: { db: Firestore; uid: string; vapidKey?:string; assignedSite?:string }) {
  const drill = db.app.options.projectId === 'fireguard-h52-7b4c91'
  const site = drill ? 'SIMULATION' : assignedSite ?? new URLSearchParams(location.search).get('site') ?? ''
  const [selection, setSelection] = useState({ site: /^[\w-]{1,48}$/.test(site)?site:'', revision: 0 })
  return (
    <main className="main grid gap-5">
      {new URLSearchParams(location.search).get('testPush')==='1' &&
        <p role="status" className="panel p-4">SIMULATION · You opened a test notification. {drill ? 'Confirm receipt below.' : 'No incident was created. The building records below remain operational.'}</p>}
      <div className="page-head">
        <div>
          <h1>Building records</h1>
          <p>{drill ? 'SIMULATION · Test accounts only · No emergency dispatch' : 'Verified receiver history · Experimental · No emergency dispatch'}</p>
        </div>
        {!drill && !assignedSite && <form
          className="flex flex-wrap gap-2 items-end"
          onSubmit={(e) => {
            e.preventDefault()
            const site = String(new FormData(e.currentTarget).get('site'))
            if (/^[a-zA-Z0-9_-]{1,48}$/.test(site)) setSelection((s) => ({ site, revision: s.revision + 1 }))
          }}
        >
          <label className="form-field">
            Building ID
            <input name="site" required pattern="[a-zA-Z0-9_\-]{1,48}" maxLength={48} />
          </label>
          <Button variant="primary">Open building</Button>
        </form>}
      </div>
      {selection.site && <Records key={selection.revision} site={selection.site} db={db} uid={uid} vapidKey={vapidKey} />}
    </main>
  )
}
