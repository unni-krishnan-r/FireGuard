import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Building2, ChevronDown, Clock3, Radio, TriangleAlert } from 'lucide-react'
import { initializeApp } from 'firebase/app'
import { browserSessionPersistence, connectAuthEmulator, initializeAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut } from 'firebase/auth'
import { connectFirestoreEmulator, getFirestore } from 'firebase/firestore'
import { MetricTiles, Telemetry } from './dashboard'
import { formatReading } from './monitoring'
import { Button } from './ui'
import { sessions as demos, validRegistry, statusState, statusClock, freshness } from './receipts'
import type { Session, Transition, Reading } from './receipts'
import { useFeed } from './sessionFeed'

declare const __FIREGUARD_RELEASE__: ReturnType<typeof import('./commissioning').approvedViewer>
const live = new URLSearchParams(location.search).get('mode') === 'operational'
const release = __FIREGUARD_RELEASE__
const sessions = live && release ? [release.registration] : demos

function initializeViewer() {
  if (live) {
    if (!release || release.origin !== location.origin || !validRegistry(sessions,'operational')) return null
  } else if (!validRegistry(demos) || !['127.0.0.1','localhost'].includes(location.hostname)) return null
  const app = initializeApp(live ? release!.options : {projectId:'demo-fireguard-local',apiKey:'demo-only'},
    live ? 'fireguard-operational' : 'fireguard-emulator')
  const auth = initializeAuth(app,{persistence:browserSessionPersistence})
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
    {brand}<span className="simulation">{live ? 'Operational · '+release!.options.projectId : 'Local Firebase emulator · Synthetic only'}</span>
    <h1>Open session viewer</h1>
    <p className="muted">{live ? 'Use the verified operator account for this project.' : 'Use a disposable emulator account. Never enter a real password.'}</p>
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

export default function Emulator({brand}: {brand: ReactNode}) {
  const [uid, setUid] = useState<string | null>()
  const [session, setSession] = useState(sessions[0])
  const [generation, reconnect] = useState(0)
  useEffect(() => viewer ? onAuthStateChanged(viewer.auth, user => setUid(user?.uid ?? null)) : undefined, [])
  if (!viewer) return <p>Viewer disabled for this environment.</p>
  if (uid === undefined) return <p>Checking authentication…</p>
  if (!uid) return <Login brand={brand}/>
  const choices = sessions.filter(s => s.site === session.site)
  return <>
    <header className="topbar flex-wrap py-3">{brand}
      <div className="flex gap-3 items-center flex-wrap">
        <span className="simulation">{live ? 'Operational · '+release!.options.projectId : 'Synthetic · Firebase emulator'}</span>
        <a href="?mode=simulation">Standalone simulation</a>
        <Button onClick={() => signOut(viewer.auth)}>Sign out</Button>
      </div>
    </header>
    <main className="main">
      <div className="page-head">
        <div><h1>Session overview</h1><p>{live ? 'Experimental serial input · No emergency alerts' : 'Experimental readings · No physical monitoring or emergency alerts'}</p></div>
        <div className="page-actions">
          <Select label="Site" value={session.site} options={[...new Set(sessions.map(s => s.site))]} select={site => setSession(sessions.find(s => s.site === site)!)} />
          <Select label="Session" value={session.session} options={choices.map(s => s.session)} select={v => setSession(choices.find(s => s.session === v)!)} />
          <Button onClick={() => reconnect(generation+1)}>Reconnect</Button>
        </div>
      </div>
      <Overview key={[uid,session.stream,generation].join(':')} session={session}/>
      <footer className="main-footer"><span>Source age unknown · Backlog can arrive late</span><span>Historical pages show up to 60 receipts</span></footer>
    </main>
  </>
}

const value = (n?: number | null, unit = '') => formatReading(n, v => v + unit)
const actions: Record<string,string> = {open:'Opened', escalate:'Escalated', close:'Closed'}

const pageTime = statusClock()

function Overview({session}: {session: Session}) {
  const {view, status, report, history, pageError} = useFeed(viewer!.db,session)
  const [selected, select] = useState(session.rooms[0])
  const [period, setPeriod] = useState(30)
  const [now, tick] = useState(pageTime)
  useEffect(() => {
    const timer = setInterval(() => tick(pageTime()), 1000)
    return () => clearInterval(timer)
  }, [])
  const focus = view?.rooms.find(r => r.id === selected)
  const samples = history('sample_room',selected)
  const incidents = history('incident')
  const chart = (samples.rows as Reading[]).slice().reverse().map(r=>({time:r.at*1000, readings:{[selected]:{...r,flame:null}}}))
  if (!view || !focus) return <section className="panel p-6" role="status">{status} · Session data unavailable</section>
  const active = view.rooms.filter(r => r.active).length
  const known = view.rooms.filter(r => r.state).length
  const connected = status === 'Connected'
  const validity = statusState(session,report,connected,now)
  const current = validity === 'Current' ? report : undefined
  const binding = session.binding
  const controls = (page: typeof samples) => <div className="flex items-center gap-2 py-2 flex-wrap">
    <Button disabled={!page.load} onClick={page.load}>Older</Button>
    <Button disabled={!page.older || page.busy} onClick={page.latest}>Latest</Button>
    <span className="muted">{page.older ? 'Historical page' : 'Latest page'} · {page.rows.length} records</span>
  </div>
  const age = Math.max(0, Math.floor((now - view.received)/1000))
  return <>
    <MetricTiles active={active} tiles={[
      {title:'Registered rooms',value:view.rooms.length,icon:Building2,color:'blue',detail:session.site + ' · ' + session.session},
      {title:'Active incidents',value:known===view.rooms.length ? active : active ? active+'+' : '—',icon:TriangleAlert,color:'red',detail:'Last reported · ' + known + '/' + view.rooms.length + ' states known'},
      {title:'Firestore listener',value:connected ? 'Connected' : 'Offline',icon:Radio,color:connected ? 'green':'orange',detail:connected ? 'Session listeners' : 'Stale · retrying'},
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
          <span>Sync {current.sync}</span><span>Storage {current.storage}</span>
          <strong>Pending {current.pending??'—'}</strong><strong>Deferred {current.deferred??'—'}</strong><strong>Dead {current.dead??'—'}</strong>
        </> : <span>Detection, acquisition, sync, storage and queue counts unavailable</span>}
      </div>
      <div className="muted flex flex-wrap gap-x-5 break-all"><span>Session {binding.demo_id}</span><span>Acquisition {binding.acquisition_id}</span></div>
    </section>
    <section className="panel mb-4">
      <div className="panel-head"><div><h2>Room readings</h2><p>Last reported values · Both ADC channels are uncalibrated</p></div>
        <Select label="Chart room" value={selected} select={select} options={session.rooms}/></div>
      <div className="table-scroll"><table><thead><tr>{['Building / floor / room','Temperature','Humidity','MQ-2 ADC','Flame ADC','Severity','Sensor health','Telemetry','Source time'].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{view.rooms.map(({id,last,state}) => {
          const fresh = freshness(last?.at,view.advanced[id],now,connected,view.initial)
          const level = state?.severity
          const reliable = fresh === 'Receiving' && current?.acquisition === 'healthy' &&
            current.detection === 'healthy' && state?.health === 'HEALTHY' && !state?.caution
          const tone = level === 'CRITICAL' ? 'critical' : level === 'WARNING' || level === 'WATCH' ? 'warning' : level === 'NORMAL' && reliable ? 'normal' : 'insufficient'
          return <tr key={id}><td><button className="font-semibold" onClick={() => select(id)}>{id}</button> <small className="muted">{binding.nodes[id]}</small></td>
            <td>{value(last?.temp,' °C')}</td><td>{value(last?.humidity,' %')}</td><td>{value(last?.mq2)}</td><td>{value(last?.optical)}</td>
            <td><span className={'status status-'+tone}>{level ?? 'Unavailable'}</span></td>
            <td>{state?.health ?? 'Unavailable'}{state?.caution && <small className="block text-alert">{state.caution}</small>}</td><td className={fresh === 'Stale' ? 'text-alert':''}>{fresh}</td><td>{value(last?.at,' s')}</td>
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
            <div><strong>{e.room} · {actions[e.action]}</strong><p>+{e.at}s · Incident {e.incident?.slice(0,8)}</p></div>
            <span className={'status status-'+(e.action==='close'?'insufficient':e.severity==='CRITICAL'?'critical':'warning')}>{e.severity}</span>
          </div>)}
        </div>
        <div className="px-4">{controls(incidents)}</div>
      </section>
    </div>
  </>
}
