import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Building2, ChevronDown, Clock3, Radio, TriangleAlert } from 'lucide-react'
import { initializeApp } from 'firebase/app'
import { browserLocalPersistence, browserSessionPersistence, connectAuthEmulator, initializeAuth, onAuthStateChanged, onIdTokenChanged, signInWithEmailAndPassword, signOut } from 'firebase/auth'
import { connectFirestoreEmulator, getFirestore } from 'firebase/firestore'
import { MetricTiles, Telemetry } from './dashboard'
import { formatReading } from './monitoring'
import { Button } from './ui'
import { sessions as demos, validRegistry, statusState, statusClock, freshness, verifiedFreshness, sensorHealth, measurementLabel } from './receipts'
import type { Session, Transition, Reading, Channel } from './receipts'
import { useLocalFeed } from './localFeed'
import { useFeed } from './sessionFeed'
import Drill from './Drill'
import BuildingRecords from './BuildingRecords'
import { assignedRecipient } from './commissioning'
import Account from './Account'
import {logout} from './pushRegistration'

declare const __FIREGUARD_RELEASE__: ReturnType<typeof import('./commissioning').approvedViewer>
const local = new URLSearchParams(location.search).get('mode') === 'local'
const params = new URLSearchParams(location.search)
const release = __FIREGUARD_RELEASE__
const live = params.get('mode') === 'operational' || !!release && params.has('oobCode')
const accounts = live ? release?.options.projectId === 'fireguard-2027' :
  !release && params.get('mode') === 'emulator' && params.has('accounts')
const phoneDrill = live && release?.options.projectId === 'fireguard-h52-7b4c91'
const exercise = !live && !local && !release && new URLSearchParams(location.search).get('drill')==='1'
const sessions: Session[] = live && release ? [release.registration] : demos

function initializeViewer() {
  if (local) return null
  if (live) {
    if (!release || release.origin !== location.origin || !validRegistry(sessions,'operational')) return null
  } else if (!validRegistry(demos) || !['127.0.0.1','localhost'].includes(location.hostname)) return null
  const app = initializeApp(live ? release!.options : {projectId:'demo-fireguard-local',apiKey:'demo-only'},
    live ? 'fireguard-operational' : 'fireguard-emulator')
  const auth = initializeAuth(app,{persistence:accounts ? [browserLocalPersistence,browserSessionPersistence] : browserSessionPersistence})
  if (!live) connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
  const db = getFirestore(app)
  if (!live) connectFirestoreEmulator(db,'127.0.0.1',8080)
  return {auth,db}
}
const viewer = initializeViewer()

function Login({brand}: {brand: ReactNode}) {
  const [error, setError] = useState(false)
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    setError(false)
    try {
      await signInWithEmailAndPassword(viewer!.auth, String(data.get('email')), String(data.get('password')))
    } catch { setError(true) }
  }
  return <div className="login-screen"><form className="panel login-panel" onSubmit={login}>
    {brand}<span className="simulation">{phoneDrill ? 'SIMULATION · No emergency dispatch' : live ? 'Operational · '+release!.options.projectId : 'Local Firebase emulator · Synthetic only'}</span>
    <h1>{phoneDrill ? 'Phone notification drill' : 'Open session viewer'}</h1>
    <p className="muted">{phoneDrill ? 'Use the assigned test account for this phone.' : live ? 'Use the verified operator account for this project.' : 'Use a disposable emulator account. Never enter a real password.'}</p>
    {exercise && <p>Open this URL in two separate windows. Sign in as user@example.invalid in one and officer@example.invalid in the other.</p>}
    <label className="form-field w-full">Email<input required type="email" name="email" autoComplete="off" /></label>
    <label className="form-field w-full">Password<input required type="password" name="password" autoComplete="off" /></label>
    {error && <p role="alert">Sign-in failed. Check the selected environment and account.</p>}
    <Button variant="primary" className="w-full">{live ? 'Sign in' : 'Sign in locally'}</Button>
    <a className="muted" href="?mode=simulation">Open standalone simulation</a>
  </form></div>
}

function Select({label, options, value, select}: {label:string; options:string[]; value:string; select:(v:string)=>void}) {
  return <label className="select-wrap"><select aria-label={label} value={value} onChange={e => select(e.target.value)}>
    {options.map(o => <option key={o} value={o}>{o}</option>)}</select><ChevronDown size={14}/></label>
}

function LocalSession({password, lock, brand}: {password:string; lock:()=>void; brand:ReactNode}) {
  const {session,feed,gateway}=useLocalFeed(password)
  return <>
    <header className="topbar flex-wrap py-3">{brand}
      <span className="simulation">Local FG3 · Cloud disabled</span>
      <Button onClick={lock}>Lock viewer</Button>
    </header>
    <main className="main">
      <div className="page-head"><div><h1>Room monitor</h1>
        <p>Experimental · On-screen alerts only · No emergency services contacted</p></div></div>
      {session && gateway && <section role="status" className="panel mb-4 p-4">
        <strong className={gateway==='MainUnit connected'?'':'text-alert'}>{gateway}</strong>
        {gateway!=='MainUnit connected' && <p className="muted">No current gateway feed. Any previous readings are historical.</p>}
      </section>}
      {session ? <SessionOverview session={session} feed={feed}/> :
        <section className="panel p-6" role="status">{feed.status}
          {feed.status==='Access denied' && <Button onClick={lock}>Try again</Button>}</section>}
    </main>
  </>
}

function LocalLogin({brand}:{brand:ReactNode}) {
  const [password,setPassword]=useState('')
  if (location.origin!=='http://127.0.0.1:8765' || release) return <p>Local receiver required.</p>
  if (password) return <LocalSession password={password} lock={()=>setPassword('')} brand={brand}/>
  return <div className="login-screen"><form className="panel login-panel" onSubmit={e=>{
    e.preventDefault()
    setPassword(String(new FormData(e.currentTarget).get('password')))
  }}>
    {brand}<span className="simulation">Local FG3 · Cloud disabled</span>
    <h1>Open room monitor</h1>
    <p className="muted">Use the temporary passphrase you set in the receiver console.</p>
    <label className="form-field w-full">Viewer passphrase<input type="password" required name="password" minLength={16} maxLength={128} autoComplete="off"/></label>
    <Button variant="primary" className="w-full">Unlock viewer</Button>
  </form></div>
}

export default function Emulator({brand}: {brand: ReactNode}) {
  if (accounts && viewer) return <Account {...viewer} brand={brand} session={sessions[0]}
    vapidKey={release?.vapidKey} operator={<FirebaseViewer brand={brand}/>}/>
  return local ? <LocalLogin brand={brand}/> : <FirebaseViewer brand={brand}/>
}

function FirebaseViewer({brand}: {brand: ReactNode}) {
  const buildings = phoneDrill || !accounts && params.get('buildings')==='1'
  const [uid, setUid] = useState<string | null>()
  const [session, setSession] = useState(() => sessions.find(s =>
    !live && s.fg3 && new URLSearchParams(location.search).get('session') === 'fg3') ?? sessions[0])
  const [generation, reconnect] = useState(0)
  useEffect(() => viewer ? onAuthStateChanged(viewer.auth, user => setUid(user?.uid ?? null)) : undefined, [])
  if (!viewer) return <p>Viewer disabled for this environment.</p>
  if (uid === undefined) return <p>Checking authentication…</p>
  if (!uid) return <Login brand={brand}/>
  const choices = sessions.filter(s => s.site === session.site)
  return <>
    <header className="topbar flex-wrap py-3">{brand}
      <div className="flex gap-3 items-center flex-wrap">
        <span className="simulation">{phoneDrill ? 'SIMULATION · No dispatch' : live ? 'Operational · '+release!.options.projectId : 'Synthetic · Firebase emulator'}</span>
        {accounts ? <a href="?mode=operational">My buildings</a> : live && !phoneDrill && <a href={buildings?'?mode=operational':'?mode=operational&buildings=1'}>{buildings?'Session viewer':'Building records'}</a>}
        <a href="?mode=simulation">Standalone simulation</a>
        <Button onClick={async () => {
          if (live && release?.vapidKey) return logout(viewer.db,session.site)
          await signOut(viewer.auth)
        }}>Sign out</Button>
      </div>
    </header>
    {buildings ? <BuildingRecords key={uid} uid={uid} db={viewer.db} vapidKey={live ? release?.vapidKey : undefined}/> : <main className="main">
      <div className="page-head">
        <div><h1>Session overview</h1><p>{live ? 'Experimental gateway input · On-screen alerts only' : 'Experimental readings · Simulated alerts only'}</p></div>
        <div className="page-actions">
          <Select label="Site" value={session.site} options={[...new Set(sessions.map(s => s.site))]} select={site => setSession(sessions.find(s => s.site === site)!)} />
          <Select label="Session" value={session.session} options={choices.map(s => s.session)} select={v => setSession(choices.find(s => s.session === v)!)} />
          <Button onClick={() => reconnect(generation+1)}>Reconnect</Button>
        </div>
      </div>
      <Overview key={[uid,session.stream,session.binding.demo_id,generation].join(':')} session={session} uid={uid}/>
      <footer className="main-footer"><span>Source age unknown · Backlog can arrive late</span><span>Historical pages show up to 60 receipts</span></footer>
    </main>}
  </>
}

const value = (n?: number | null, unit = '') => formatReading(n, v => v + unit)
const actions: Record<string,string> = {open:'Opened', escalate:'Escalated', close:'Closed'}

const pageTime = statusClock()

function incidentTime(events:Transition[], incident:string, last?:Reading) {
  const opened = events.find(e=>e.incident===incident && e.action==='open')
  if (opened?.verifiedMs) return 'Opened · '+new Date(opened.verifiedMs).toISOString()
  if (opened) return 'Opened · +'+opened.at+' s'
  if (last?.verified?.state.incident===incident) return 'Last verified · '+new Date(last.verified.ms).toISOString()
  return 'Opening time unavailable'
}

function Overview({session,uid}: {session: Session;uid:string}) {
  const feed=useFeed(viewer!.db,session)
  const [recipient,setRecipient] = useState<ReturnType<typeof assignedRecipient>>()
  useEffect(()=>{
    if (!live || !viewer) return
    let revision=0
    const stop=onIdTokenChanged(viewer.auth,user=>{
      const current=++revision
      setRecipient(undefined)
      if (user?.uid===uid) void user.getIdTokenResult().then(({claims})=>{
        if (current===revision) setRecipient(assignedRecipient(session,claims))
      }).catch(()=>{})
    })
    return ()=>{revision++; stop()}
  },[session,uid])
  const drill = exercise && session.fg3 && session.binding.environment==='synthetic'
  return <>
    {drill && feed.view && <Drill db={viewer!.db} uid={uid} session={session} incidents={feed.view.incidents}
      connected={feed.status==='Connected'}/>}
    <SessionOverview session={session} feed={feed} recipient={recipient}/>
  </>
}

function SessionOverview({session,feed,recipient}: {session:Session; feed:ReturnType<typeof useFeed>; recipient?:ReturnType<typeof assignedRecipient>}) {
  const {view, status, report, history, pageError} = feed
  const [selected, select] = useState(session.rooms[0])
  const [acknowledged,acknowledge] = useState<string>()
  const [period, setPeriod] = useState(30)
  const [now, tick] = useState(pageTime)
  useEffect(() => {
    const timer = setInterval(() => tick(pageTime()), 1000)
    return () => clearInterval(timer)
  }, [])
  const focus = view?.rooms.find(r => r.id === selected)
  const samples = history('sample_room',selected)
  const incidents = history('incident')
  const chart = (samples.rows as Reading[]).slice().reverse().map(r=>({time:r.at*1000, optical:r.optical, readings:{[selected]:{...r,flame:null}}}))
  if (live && status === 'No live session yet') return <section className="panel p-6" role="status">
    <h2>Signed in · No live session yet</h2>
    <p>Choose Reconnect once the detection engine starts publishing.</p>
    <a className="underline" href="?mode=simulation">Explore the dashboard with simulated readings</a>
  </section>
  if (!view || !focus) return <section className="panel p-6" role="status">{status} · Session data unavailable</section>
  const active = view.rooms.filter(r => r.active).length
  const known = view.rooms.filter(r => r.state && (!session.fg3 || r.last?.verified || r.active)).length
  const connected = status === 'Connected'
  const validity = statusState(session,report,connected,now)
  const current = validity === 'Current' ? report : undefined
  const binding = session.binding
  const controls = (page: typeof samples) => local ? <p className="muted px-4 py-2">Latest {page.rows.length} of up to 60 records</p> : <div className="flex items-center gap-2 py-2 flex-wrap">
    <Button disabled={!page.load} onClick={page.load}>Older</Button>
    <Button disabled={!page.older || page.busy} onClick={page.latest}>Latest</Button>
    <span className="muted">{page.older ? 'Historical page' : 'Latest page'} · {page.rows.length} records</span>
  </div>
  const age = Math.max(0, Math.floor((now - view.received)/1000))
  return <>
    {view.rooms.filter(room=>room.active).map(room=>{
      const critical=room.state?.severity==='CRITICAL'
      const assigned=recipient?.room===room.id
      const historical=!current || (session.fg3 && verifiedFreshness(room.last,room.state,now,current)!=='Receiving')
      return <section key={room.id} role={critical?'alert':'status'} className={'room-alert '+(critical?'urgent':'')}>
        <TriangleAlert size={22}/>
        <div>{assigned && <p>Detected · {recipient.role==='officer'?'Responsible officer':'User'} notification</p>}
          <strong>{binding.environment==='synthetic'?'Simulated · ':''}{critical?'Emergency alert':'Active incident'} · {room.id} · {room.state?.severity}</strong>
          {binding.environment==='operational' && <p>Experimental detector alert · Fire unconfirmed. Check sensor faults and freshness.</p>}
          <p className="break-all">{historical?'Last known state · Check connection':'Last reported state'} · Incident {room.active} · On-screen only</p>
          <p>{incidentTime(view.incidents,room.active!,room.last)}</p></div>
        {assigned && (acknowledged===room.active ? <span>Acknowledged on this screen only</span> :
          <Button onClick={()=>acknowledge(room.active!)}>Acknowledge on this screen</Button>)}
        <Button onClick={()=>{select(room.id); document.querySelector('.receiver-table')?.scrollIntoView({block:'center'})}}>View readings</Button>
      </section>
    })}
    <MetricTiles active={active} tiles={[
      {title:'Registered rooms',value:view.rooms.length,icon:Building2,color:'blue',detail:session.site + ' · ' + session.session},
      {title:'Active incidents',value:known===view.rooms.length ? active : active ? active+'+' : '—',icon:TriangleAlert,color:'red',detail:'Last reported · ' + known + '/' + view.rooms.length + ' states known'},
      {title:local?'Local receiver':'Firestore listener',value:connected ? 'Connected' : 'Offline',icon:Radio,color:connected ? 'green':'orange',detail:connected ? local?'Local dashboard':'Session listeners' : 'Stale · retrying'},
      {title:'Last snapshot',value:age,unit:'s ago',icon:Clock3,color:'orange',detail:'Browser · ' + new Date(view.received).toLocaleTimeString()},
    ]}/>
    <section className="panel mb-4 p-4 text-sm" aria-label="Runtime status">
      <div className="flex justify-between flex-wrap gap-2">
        <strong>Gateway {binding.gateway} · {binding.environment}</strong>
        <span role="status" className={current ? 'muted':'text-alert'}>Status {validity} · {report && validity!=='Unavailable' ? 'Updated '+new Date(report.updated_ms).toLocaleTimeString() : 'Update unavailable'}</span>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 my-2" data-runtime={validity}>
        {current ? <>
          <span>Detection {current.detection}</span><span>Acquisition {current.acquisition}</span>
          <span>{local?'Cloud disabled':'Sync '+current.sync}</span><span>Storage {current.storage}</span>
          <strong>Pending {current.pending??'—'}</strong><strong>Deferred {current.deferred??'—'}</strong><strong>Dead {current.dead??'—'}</strong>
        </> : <span>Detection, acquisition, sync, storage and queue counts unavailable</span>}
      </div>
      <div className="muted flex flex-wrap gap-x-5 break-all"><span>Session {binding.demo_id}</span><span>Acquisition {binding.acquisition_id}</span></div>
    </section>
    <section className="panel mb-4">
      <div className="panel-head"><div><h2>Room readings</h2><p>Last reported values · Both ADC channels are uncalibrated</p>
        {session.fg3 && <p>{live || local ? 'Authenticated FG3' : 'Synthetic FG3'} · Verification time is the gateway proof response. Stale readings are historical.</p>}</div>
        <Select label="Chart room" value={selected} select={select} options={session.rooms}/></div>
      <div className="table-scroll"><table className="receiver-table"><thead><tr>{['Building / floor / room','Temperature','Humidity','MQ-2 ADC','Flame ADC','Severity','Incident','Sensor health','Telemetry',...(session.fg3 ? ['Last verified (UTC)'] : []),'Source time'].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{view.rooms.map(({id,last,state,active}) => {
          const fresh = session.fg3 ? verifiedFreshness(last,state,now,current) :
            freshness(last?.at,view.advanced[id],now,connected,view.initial)
          const level = state?.severity
          const reliable = fresh === 'Receiving' && current?.acquisition === 'healthy' &&
            current.detection === 'healthy' && (local || current.sync === 'healthy') && current.storage === 'healthy' &&
            state?.health === 'HEALTHY' && !state?.caution
          const tone = level === 'CRITICAL' ? 'critical' : level === 'WARNING' || level === 'WATCH' ? 'warning' : level === 'NORMAL' && reliable ? 'normal' : 'insufficient'
          function cell(key:Channel, label:string, unit='') {
            const note = session.fg3 ? measurementLabel(last,key,fresh) : ''
            return <td data-label={label}>{note==='Invalid' || note==='Unavailable' ? note : <>
              {value(last?.[key],unit)}{note && <small className="block text-alert">{note}</small>}
            </>}</td>
          }
          return <tr key={id}><td><button className="font-semibold" onClick={() => select(id)}>{id}</button> <small className="muted">{binding.nodes[id]}</small></td>
            {cell('temp','Temperature',' °C')}{cell('humidity','Humidity',' %')}{cell('mq2','MQ-2 ADC')}{cell('optical','Flame ADC')}
            <td data-label="Severity"><span className={'status status-'+tone}>{level ?? 'Unavailable'}</span></td>
            <td data-label="Incident">{active ? 'Active · '+active.slice(0,8) : !state || (session.fg3 && !last) ? 'Unavailable' : state.action === 'close' ? 'Closed' : 'None reported'}</td>
            <td data-label="Sensor health">{sensorHealth(state?.health, !!session.fg3 && fresh !== 'Receiving')}{state?.caution && <small className="block text-alert">{state.caution}</small>}
              {last?.verified?.faults.map(fault => <small key={fault} className="block text-alert">{fault.replace(/_/g,' ')}</small>)}
              {current?.fg3?.[id].review && <small className="block text-alert">Critical evidence pending review</small>}</td>
            <td data-label="Telemetry" className={fresh === 'Receiving' ? '' : 'text-alert'}>{fresh}
              {last?.verified?.transport && <small className="block muted">Last via {last.verified.transport==='rtdb'?'Wi-Fi · Firebase':'USB'}</small>}
              {last?.verified?.publicationMs && <small className="block muted">Routine updates every 20 s · Last sample {Math.max(0,Math.floor((now-last.verified.ms)/1000))} s ago</small>}</td>
            {session.fg3 && <td data-label="Last verified (UTC)">{last?.verified ? new Date(last.verified.ms).toISOString() : 'Unavailable'}</td>}
            <td data-label="Source time">{value(last?.at,' s')}</td>
          </tr>
        })}</tbody></table></div>
    </section>
    {pageError && <p role="alert">History unavailable. Check the connection and session grant.</p>}
    <div className="overview-grid">
      <div><Telemetry rooms={[focus]} stamp={chart[chart.length-1]?.time??0} period={period} setPeriod={setPeriod} history={chart} single elapsed/>
        {controls(samples)}</div>
      <section className="panel"><div className="panel-head"><div><h2>Incident history</h2><p>Newest first · Source elapsed seconds</p></div></div>
        <div className="max-h-72 overflow-y-auto">
          {!incidents.rows.length && <p className="muted p-5">No incident receipts available.</p>}
          {(incidents.rows as Transition[]).map(e => <div className="list-row" key={e.room+'-'+e.at}>
            <div className="break-all"><strong>{e.room} · {actions[e.action]}</strong><p>+{e.at}s · Incident {e.incident}</p>
              {e.verifiedMs && <p>{new Date(e.verifiedMs).toISOString()}</p>}</div>
            <span className={'status status-'+(e.action==='close'?'insufficient':e.severity==='CRITICAL'?'critical':'warning')}>{e.severity}</span>
          </div>)}
        </div>
        <div className="px-4">{controls(incidents)}</div>
      </section>
    </div>
  </>
}
