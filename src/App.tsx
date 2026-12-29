import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { ArrowDownToLine, ArrowRight, Bell, Building2, ChevronDown, ChevronLeft, ChevronRight, CircleCheck, Clock3, FlaskConical, Flame, LayoutDashboard, LogOut, Map, Menu, Moon, Plus, Radio, Settings, Sun, TriangleAlert, WifiOff } from 'lucide-react'
import { FloorPlan, Metrics, RoomTable, Status, Telemetry } from './dashboard'
import { clock, finite, formatFlame, formatReading, fullDate, fullRoomId, initialBuildings, initialFloors, initialGateways, initialNodes, initialRooms, nodeOnline, reading, roomStatus, seedHistory, seedIncidents } from './monitoring'
import type { RoomView } from './monitoring'
import type { Layout } from './layout-editor'
import { Button, Modal } from './ui'

const navigation = [
  { label: 'MONITORING', items: [{ name: 'Overview', icon: LayoutDashboard }, { name: 'Buildings & rooms', icon: Building2 }, { name: 'Floor plan', icon: Map }] },
  { label: 'OPERATIONS', items: [{ name: 'Emergency alerts', icon: TriangleAlert }, { name: 'Incident history', icon: Clock3 }, { name: 'Devices', icon: Radio }] },
  { label: 'PREFERENCES', items: [{ name: 'Settings', icon: Settings }] },
] as const
type Page = (typeof navigation)[number]['items'][number]['name']
type AddType = 'Building' | 'Floor' | 'Room'
type DeviceType = 'Gateway' | 'RoomNode'
const descriptions: Record<Page, string> = {
  Overview: 'Real-time environmental and fire safety monitoring.',
  'Buildings & rooms': 'Configure buildings, floors, and the rooms you monitor.',
  'Floor plan': 'Explore room-level risk and customize the selected floor layout.',
  'Emergency alerts': 'Review and acknowledge simulated fire safety alerts.',
  'Incident history': 'Review recorded events for the selected building.',
  Devices: 'Register simulated gateways and RoomNodes and manage their connectivity.',
  Settings: 'Manage your display and simulated notification preferences.',
}

function Brand() {
  return <div className="brand"><span className="brand-mark"><Flame size={24} strokeWidth={2.15} />
  </span><span className="brand-name">Fire<span>Guard</span><small>SAFETY CONTROL CENTER</small></span></div>
}

function Switch({ value, onChange, label }: { value: boolean; onChange: () => void; label: string }) {
  return <button className="switch" type="button" role="switch" aria-checked={value} aria-label={label} onClick={onChange}><span /></button>
}

function ListPanel({ title, detail, children }: { title: string; detail: string; children: ReactNode }) {
  return <section className="panel list-panel"><div className="panel-head"><div><h2>{title}</h2><p>{detail}</p></div></div>{children}</section>
}

const Buildings = lazy(() => import('./buildings'))
const managed = document.getElementById('root')?.dataset.buildings === 'true'
const Emulator = lazy(() => import('./Emulator'))

declare const __FIREGUARD_RELEASE__: ReturnType<typeof import('./commissioning').approvedViewer>
export default function App() {
  const params = new URLSearchParams(location.search)
  if (__FIREGUARD_RELEASE__?.options.projectId === 'fireguard-2027' && params.has('oobCode')) {
    if (['verifyEmail','resetPassword'].includes(params.get('mode') ?? ''))
      return <Suspense fallback={<p>Opening account…</p>}><Emulator brand={<Brand />} /></Suspense>
    // Preserve Firebase's built-in recovery handler for other account actions.
    location.replace('/__/auth/action' + location.search)
    return null
  }
  if (__FIREGUARD_RELEASE__ && !new URLSearchParams(location.search).has('mode'))
    history.replaceState(null,'',__FIREGUARD_RELEASE__.vapidKey && __FIREGUARD_RELEASE__.options.projectId!=='fireguard-2027'?'?mode=operational&buildings=1':'?mode=operational')
  if (managed && new URLSearchParams(location.search).get('mode') !== 'demo')
    return <Suspense fallback={<p>Opening buildings...</p>}><Buildings /></Suspense>
  return ['emulator','operational','local'].includes(new URLSearchParams(location.search).get('mode') ?? '')
    ? <Suspense fallback={<p>Opening session viewer…</p>}><Emulator brand={<Brand />} /></Suspense>
    : <Simulation />
}

function Simulation() {
  const [page, setPage] = useState<Page>('Overview')
  const [buildings, setBuildings] = useState(initialBuildings)
  const [floors, setFloors] = useState(initialFloors)
  const [rooms, setRooms] = useState(initialRooms)
  const [gateways, setGateways] = useState(initialGateways)
  const [nodes, setNodes] = useState(initialNodes)
  const [layouts, setLayouts] = useState<Record<string, Layout>>({})
  const [incidents, setIncidents] = useState(() => seedIncidents(Date.now()))
  const [buildingId, setBuildingId] = useState('hq')
  const [floorId, setFloorId] = useState('f1')
  const [stamp, setStamp] = useState(Date.now)
  const [history, setHistory] = useState(() => seedHistory(stamp))
  const [tick, setTick] = useState(0)
  const [period, setPeriod] = useState(60)
  const [light, setLight] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const [mobileNav, setMobileNav] = useState(false)
  const [notifications, setNotifications] = useState(false)
  const [connectionEvents, setConnectionEvents] = useState<{ buildingId: string; title: string; time: number }[]>([])
  const [signedIn, setSignedIn] = useState(true)
  const [roomId, setRoomId] = useState<string | null>(null)
  const [testRooms, setTestRooms] = useState<Record<string, boolean>>({})
  const [addType, setAddType] = useState<AddType | null>(null)
  const [deviceType, setDeviceType] = useState<DeviceType | null>(null)
  const [prefs, setPrefs] = useState({ critical: true, warning: true, connectivity: false })
  const [formError, setFormError] = useState('')
  const modalTrigger = useRef<HTMLElement | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const interval = window.setInterval(() => { setStamp(Date.now()); setTick(n => n + 1) }, 5000)
    return () => window.clearInterval(interval)
  }, [])
  useEffect(() => {
    const samples = Object.fromEntries(rooms.map(room => [room.id, reading(room, nodeOnline(nodes.find(node => node.roomId === room.id), gateways), tick)]))
    setHistory(old => [...old.filter(sample => sample.time < stamp && sample.time >= stamp - 21_600_000), { time: stamp, readings: samples }])
  }, [rooms, gateways, nodes, stamp, tick])
  useEffect(() => { document.documentElement.dataset.theme = light ? 'light' : 'dark' }, [light])
  useEffect(() => { document.title = signedIn ? `${page} · FireGuard` : 'Demo sign in · FireGuard' }, [page, signedIn])

  const building = buildings.find(item => item.id === buildingId)!
  const buildingFloors = floors.filter(item => item.buildingId === buildingId)
  const buildingGateways = gateways.filter(gateway => gateway.buildingId === buildingId)
  const gatewayCount = buildingGateways.filter(gateway => gateway.online).length
  const selectedFloor = buildingFloors.find(f => f.id === floorId)
  const buildingRooms: RoomView[] = rooms.filter(room => buildingFloors.some(floor => room.floorId === floor.id)).map(room => {
    const online = nodeOnline(nodes.find(node => node.roomId === room.id), buildingGateways)
    const snapshot = reading(room, online, tick)
    return { ...room, fullId: fullRoomId(building, buildingFloors.find(floor => floor.id === room.floorId)!, room.code), online, snapshot, status: roomStatus(snapshot) }
  })
  const buildingNodes = nodes.filter(node => buildingRooms.some(room => room.id === node.roomId))
  const freeRooms = buildingRooms.filter(room => !buildingNodes.some(node => node.roomId === room.id))
  const floorRooms = buildingRooms.filter(room => room.floorId === floorId)
  const selectedRoom = buildingRooms.find(room => room.id === roomId)
  const buildingIncidents = incidents.filter(item => buildingRooms.some(room => room.id === item.roomId))
  const activeIncidents = buildingIncidents.filter(item => !item.acknowledged)
  const notificationIncidents = activeIncidents.filter(item => prefs[item.level])
  const notificationConnections = prefs.connectivity ? connectionEvents.filter(item => item.buildingId === buildingId) : []
  const onlineCount = buildingRooms.filter(room => room.online).length
  const hasReadings = buildingRooms.some(({ snapshot }) => snapshot && (finite(snapshot.temp) || finite(snapshot.humidity) || finite(snapshot.mq2) || typeof snapshot.flame === 'boolean'))
  const incidentRoom = (id: string) => {
    const room = buildingRooms.find(item => item.id === id)
    return room ? `${room.name} · ${room.fullId}` : 'Unknown room'
  }

  function go(next: Page) {
    setPage(next); setMobileNav(false)
    window.scrollTo(0, 0)
    requestAnimationFrame(() => heading.current?.focus({ preventScroll: true }))
  }

  function selectBuilding(id: string) {
    setBuildingId(id)
    setFloorId(floors.find(f => f.buildingId === id)?.id ?? '')
  }

  function openRoom(id: string) {
    modalTrigger.current = document.activeElement as HTMLElement
    setRoomId(id)
  }

  function openAdd(kind: AddType) {
    modalTrigger.current = document.activeElement as HTMLElement
    setFormError('')
    setAddType(kind)
  }

  function openRegistration(kind: DeviceType) {
    modalTrigger.current = document.activeElement as HTMLElement
    setFormError('')
    setDeviceType(kind)
  }

  function restoreFocus() {
    requestAnimationFrame(() => {
      if (modalTrigger.current?.isConnected) modalTrigger.current.focus()
      else heading.current?.focus()
    })
  }

  function addRecord(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const name = String(values.get('name') ?? '').trim()
    const inputCode = String(values.get('code') ?? '').trim().toUpperCase()
    const id = crypto.randomUUID()
    if (!name) { setFormError('Enter a name to continue.'); return }
    if (addType === 'Room' && selectedFloor) {
      if (!/^[A-Z0-9]+$/.test(inputCode)) { setFormError('Enter a room number using only letters and digits.'); return }
      if (floorRooms.some(room => room.code === inputCode)) { setFormError('That room number is already used on this floor.'); return }
      setRooms(items => [...items, { id, floorId, name, code: inputCode, temp: 23.5, humidity: 50, mq2: 410, flame: false }])
    } else if (addType === 'Floor') {
      setFloors(items => [...items, { id, name, buildingId, code: `F${items.filter(floor => floor.buildingId === buildingId).length + 1}` }]); setFloorId(id)
    } else if (addType === 'Building') {
      setBuildings(items => [...items, { id, name, code: `B${items.length + 1}` }]); setBuildingId(id); setFloorId('')
    }
    setAddType(null); restoreFocus()
  }

  function registerDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const id = String(values.get('id') ?? '').trim().toUpperCase()
    if (!/^[A-Z0-9][A-Z0-9_-]{0,31}$/.test(id)) { setFormError('Enter a device ID using letters, digits, hyphens, or underscores.'); return }
    if ([...gateways, ...nodes].some(device => device.id === id)) { setFormError('That device ID is already registered.'); return }
    if (deviceType === 'Gateway') setGateways(items => [...items, { id, buildingId, online: false }])
    else {
      const roomId = String(values.get('room'))
      const gatewayId = String(values.get('gateway'))
      if (!freeRooms.some(room => room.id === roomId) || !buildingGateways.some(gateway => gateway.id === gatewayId)) {
        setFormError('Choose an unassigned room and a gateway in this building.'); return
      }
      setNodes(items => [...items, { id, roomId, gatewayId, online: false }])
    }
    setDeviceType(null); restoreFocus()
  }

  function exportIncidents() {
    const cell = (value: string) => `"${(/^[=+@\-\t\r]/.test(value) ? "'" : '') + value.replace(/"/g, '""')}"`
    const csv = ['Time,Room,Room ID,Event,Severity,Status', ...buildingIncidents.map(item => [
      new Date(item.time).toISOString(), buildingRooms.find(room => room.id === item.roomId)?.name ?? '', buildingRooms.find(room => room.id === item.roomId)?.fullId ?? '', item.title, item.level, item.acknowledged ? 'Acknowledged' : 'Open',
    ].map(cell).join(','))].join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }))
    const link = document.createElement('a'); link.href = url; link.download = 'fireguard-simulated-incidents.csv'; link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  function recordConnection(title: string) {
    setConnectionEvents(events => [{ buildingId, title, time: Date.now() }, ...events].slice(0, 30))
    setStamp(Date.now())
  }

  function toggleFireTest(room: RoomView) {
    const reset = Boolean(testRooms[room.id])
    setTestRooms(old => ({ ...old, [room.id]: !reset }))
    const baseline = initialRooms.find(item => item.id === room.id)
    setRooms(old => old.map(item => item.id === room.id ? {
      ...item,
      temp: reset ? (baseline?.temp ?? 23.5) : 48.4,
      mq2: reset ? (baseline?.mq2 ?? 410) : 3200,
      flame: reset ? (baseline?.flame ?? false) : true,
    } : item))
    const time = Date.now()
    setStamp(time)
    if (!reset) setIncidents(old => [{ id: crypto.randomUUID(), roomId: room.id, title: 'Test: flame and high MQ-2 reading', level: 'critical', time, acknowledged: false }, ...old])
  }

  const ThemeIcon = light ? Moon : Sun
  const buildingSelect = <div className="select-wrap building-select"><Building2 size={16} /><select aria-label="Building" value={buildingId} onChange={e => selectBuilding(e.target.value)}>{buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select><ChevronDown size={14} /></div>
  const floorPlan = (expanded = false) => <FloorPlan key={buildingId} rooms={floorRooms} floors={buildingFloors} floorId={floorId} onFloor={setFloorId} openRoom={openRoom} expanded={expanded} layout={layouts[floorId]} onSave={expanded ? layout => setLayouts(old => ({ ...old, [floorId]: layout })) : undefined} />

  if (!signedIn) return <div className="login-screen">
    <Button className="login-theme icon-control" aria-label={light ? 'Use dark mode' : 'Use light mode'} onClick={() => setLight(!light)}><ThemeIcon size={18} /></Button>
    <section className="panel login-panel"><Brand /><span className="simulation"><FlaskConical size={15} /> Simulation mode</span><h1>Sign in to FireGuard</h1><p className="muted">Open the demo control center to explore simulated monitoring. No account or password is required.</p>
      <Button variant="primary" onClick={() => { setSignedIn(true); go('Overview') }} className="w-full">Enter demo workspace <ArrowRight size={17} /></Button>
      <p className="muted text-sm">This preview is not connected to real emergency systems.</p>
    </section>
  </div>

  return <div className={`shell ${collapsed ? 'shell-collapsed' : ''}`}>
    <aside className="sidebar desktop-sidebar">
      <div className="side-head"><Brand /><Button className="collapse-button icon-control" variant="ghost" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}</Button></div>
      <Nav page={page} go={go} alertCount={activeIncidents.length} />
      <div className="side-bottom"><div className="gateway"><span className={`gateway-icon ${gatewayCount ? '' : 'gateway-offline'}`}><Radio size={17} /></span><span className="gateway-copy"><strong>{buildingGateways.length ? `${gatewayCount}/${buildingGateways.length} gateways online` : 'No gateways registered'}</strong><small>Simulated connectivity</small></span></div>
        <button className="profile" onClick={() => setSignedIn(false)} aria-label="Sign out of demo"><span className="avatar">OP</span><span className="profile-text"><strong>Control operator</strong><small>Demo workspace</small></span><LogOut size={16} className="profile-action" /></button></div>
    </aside>
    {mobileNav && <Modal title="FireGuard navigation" description="Choose a view in the demo workspace." close={() => { setMobileNav(false); restoreFocus() }}><Nav page={page} go={go} alertCount={activeIncidents.length} /><Button className="mt-4" onClick={() => { setMobileNav(false); setSignedIn(false) }}><LogOut size={16} /> Sign out of demo</Button></Modal>}
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb"><Button className="mobile-menu icon-control" variant="ghost" aria-label="Open navigation" aria-expanded={mobileNav} onClick={() => { modalTrigger.current = document.activeElement as HTMLElement; setMobileNav(true) }}><Menu size={22} /></Button><span className="breadcrumb-root">Command Center</span><ChevronRight className="breadcrumb-divider" size={15} /><strong>{page}</strong></div>
        <div className="top-actions">{managed ? <a className="simulation" href="/">My buildings</a> : __FIREGUARD_RELEASE__ ? <a className="simulation" href="?mode=operational&buildings=1">Operational buildings</a> : <a className="simulation" href="?mode=emulator">Firebase viewer</a>}<span className="simulation"><FlaskConical size={15} /><span>Simulation mode</span></span><Button className="icon-control theme-button" variant="ghost" aria-label={light ? 'Use dark mode' : 'Use light mode'} onClick={() => setLight(!light)}><ThemeIcon size={18} /></Button>
          <Button className="icon-control notification-button" variant="ghost" aria-label={`Notifications, ${notificationIncidents.length + notificationConnections.length} available`} onClick={() => { modalTrigger.current = document.activeElement as HTMLElement; setNotifications(true) }}><Bell size={18} />{notificationIncidents.length + notificationConnections.length > 0 && <i />}</Button></div>
      </header>

      <main className="main">
        <div className="page-head"><div><h1 ref={heading} tabIndex={-1}>{page}</h1><p>{descriptions[page]}</p></div>
          {page !== 'Settings' && <div className="page-actions">{buildingSelect}{page === 'Overview' && <span className={`live-label ${hasReadings ? '' : 'live-offline'}`}><i />{hasReadings ? 'Live simulation' : 'No live readings'}</span>}{page === 'Incident history' && <Button onClick={exportIncidents}><ArrowDownToLine size={17} /> Export CSV</Button>}</div>}
        </div>
        {page === 'Overview' && <>
          <Metrics rooms={buildingRooms} active={activeIncidents.length} nodeCount={buildingNodes.length} />
          <div className="overview-grid"><Telemetry rooms={buildingRooms} stamp={stamp} period={period} setPeriod={setPeriod} history={history} />{floorPlan()}</div>
          <RoomTable rooms={buildingRooms} openRoom={openRoom} action={() => go('Buildings & rooms')} />
          <div className="main-footer"><span><FlaskConical size={14} /> Simulated data · Not for emergency use</span><span>{hasReadings ? `Simulation updated ${clock(stamp)}` : 'No available readings'}</span></div>
        </>}
        {page === 'Buildings & rooms' && <div className="content-stack">
          <ListPanel title="Building and floor setup" detail="Add locations to this demo session.">
            <div className="list-row setup-row"><div className="row-title"><span className="section-icon"><Building2 size={18} /></span><div><strong>{building.name}</strong><p>{buildingFloors.length} {buildingFloors.length === 1 ? 'floor' : 'floors'} · {buildingRooms.length} {buildingRooms.length === 1 ? 'room' : 'rooms'}</p></div></div><div className="flex flex-wrap gap-2"><Button onClick={() => openAdd('Building')}><Plus size={17} /> Building</Button><Button onClick={() => openAdd('Floor')}><Plus size={17} /> Floor</Button><Button variant="primary" disabled={!selectedFloor} onClick={() => openAdd('Room')}><Plus size={17} /> Room</Button></div></div>
            <div className="list-row setup-row"><div><strong>Selected floor</strong><p>New rooms are assigned to this floor.</p></div><div className="select-wrap"><select aria-label="Selected floor" value={floorId} onChange={e => setFloorId(e.target.value)} disabled={!buildingFloors.length}>{buildingFloors.length ? buildingFloors.map(f => <option key={f.id} value={f.id}>{f.name}</option>) : <option value="">No floors</option>}</select><ChevronDown size={14} /></div></div>
          </ListPanel>
          <RoomTable rooms={floorRooms} openRoom={openRoom} all />
        </div>}
        {page === 'Floor plan' && floorPlan(true)}
        {(page === 'Emergency alerts' || page === 'Incident history') && <ListPanel title={page === 'Emergency alerts' ? `Open alerts (${activeIncidents.length})` : `Recorded incidents (${buildingIncidents.length})`} detail="These records are simulated. No emergency services are notified.">
          {(page === 'Emergency alerts' ? activeIncidents : buildingIncidents).map(item => <div className="list-row" key={item.id}>
            <div className="row-title"><span className={`metric-icon tone-${item.level === 'critical' ? 'red' : 'orange'}`}><TriangleAlert size={18} /></span><div><strong>{item.title}</strong><p>{incidentRoom(item.roomId)} · {fullDate(item.time)}</p></div></div>
            <div className="flex flex-wrap items-center gap-3"><Status status={item.level} />{item.acknowledged ? <span className="muted">Acknowledged</span> : <Button onClick={() => setIncidents(items => items.map(i => i.id === item.id ? { ...i, acknowledged: true } : i))}>Acknowledge</Button>}</div>
          </div>)}
          {!(page === 'Emergency alerts' ? activeIncidents : buildingIncidents).length && <div className="empty py-12"><CircleCheck size={24} />No {page === 'Emergency alerts' ? 'open alerts' : 'recorded incidents'} for this building.</div>}
        </ListPanel>}
        {page === 'Devices' && <div className="content-stack">
          <ListPanel title={`Gateways (${gatewayCount}/${buildingGateways.length} online)`} detail="Each gateway controls reading availability only for the RoomNodes assigned to it.">
            <div className="list-row setup-row"><p>Register a gateway for {building.name}. New devices start offline.</p><Button onClick={() => openRegistration('Gateway')}><Plus size={17} /> Register gateway</Button></div>
            {buildingGateways.map(gateway => <div className="list-row" key={gateway.id}><div className="row-title"><span className={`metric-icon ${gateway.online ? 'tone-green' : 'section-icon'}`}>{gateway.online ? <Radio size={18} /> : <WifiOff size={18} />}</span><div><strong>{gateway.id}</strong><p>{gateway.online ? 'Online' : 'Offline'} · {buildingNodes.filter(node => node.gatewayId === gateway.id).length} assigned RoomNodes</p></div></div><Switch value={gateway.online} label={`Simulate connection for gateway ${gateway.id}`} onChange={() => { recordConnection(`Gateway ${gateway.id} ${gateway.online ? 'disconnected' : 'connected'}`); setGateways(items => items.map(item => item.id === gateway.id ? { ...item, online: !item.online } : item)) }} /></div>)}
            {!buildingGateways.length && <div className="empty py-8"><Radio size={22} />No gateways registered for this building.</div>}
          </ListPanel>
          <ListPanel title={`RoomNodes (${onlineCount}/${buildingNodes.length} online)`} detail="A RoomNode and its assigned gateway must both be online to provide simulated readings.">
            <div className="list-row setup-row"><p>{!buildingGateways.length ? 'Register a gateway before adding a RoomNode.' : !freeRooms.length ? 'Add an unassigned room to register another RoomNode.' : `${freeRooms.length} ${freeRooms.length === 1 ? 'room is' : 'rooms are'} available for registration.`}</p><Button variant="primary" disabled={!buildingGateways.length || !freeRooms.length} onClick={() => openRegistration('RoomNode')}><Plus size={17} /> Register RoomNode</Button></div>
            {buildingNodes.map(node => {
              const room = buildingRooms.find(item => item.id === node.roomId)!
              return <div className="list-row" key={node.id}><div className="row-title"><span className={`metric-icon ${room.online ? 'tone-green' : 'section-icon'}`}>{room.online ? <Radio size={18} /> : <WifiOff size={18} />}</span><div><strong>{node.id} · {room.name}</strong><p>{room.fullId} · {node.gatewayId}</p><p>{room.online ? 'Online' : node.online ? 'Unavailable · gateway offline' : 'Unavailable · RoomNode offline'}</p></div></div><Switch value={node.online} label={`Simulate connection for RoomNode ${node.id}`} onChange={() => { recordConnection(`${room.fullId} RoomNode ${node.id} ${node.online ? 'disconnected' : 'enabled'}`); setNodes(items => items.map(item => item.id === node.id ? { ...item, online: !item.online } : item)) }} /></div>
            })}
            {!buildingNodes.length && <div className="empty py-8"><Radio size={22} />No RoomNodes registered for this building.</div>}
          </ListPanel>
        </div>}
        {page === 'Settings' && <div className="content-stack">
          <ListPanel title="Appearance" detail="Choose the theme for this session."><div className="list-row"><div><strong>Light mode</strong><p>Use a light background and high-contrast controls.</p></div><Switch value={light} onChange={() => setLight(!light)} label="Light mode" /></div></ListPanel>
          <ListPanel title="Notification settings" detail="Choose what appears in the notification inbox. The emergency alert list is never filtered by these preferences.">
            {([{ key: 'critical', label: 'Critical alerts', description: 'High risk readings or flame detection.' }, { key: 'warning', label: 'Warning alerts', description: 'Elevated simulated MQ-2 or temperature readings.' }, { key: 'connectivity', label: 'Connectivity events', description: 'Gateway and RoomNode disruptions.' }] as const).map(({ key, label, description }) => <div className="list-row" key={key}><div><strong>{label}</strong><p>{description}</p></div><Switch value={prefs[key]} onChange={() => setPrefs(old => ({ ...old, [key]: !old[key] }))} label={label} /></div>)}
          </ListPanel>
          <ListPanel title="Demo session" detail="No account or backend is connected."><div className="list-row"><div><strong>Control operator</strong><p>Changes are reset on reload.</p></div><Button onClick={() => setSignedIn(false)}><LogOut size={17} /> Sign out</Button></div></ListPanel>
        </div>}
      </main>
    </div>

    {selectedRoom && <Modal title={selectedRoom.name} description={`${building.name} · ${buildingFloors.find(f => f.id === selectedRoom.floorId)?.name} · ${selectedRoom.fullId}`} close={() => { setRoomId(null); restoreFocus() }}>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4"><Status status={selectedRoom.status} /><span className="muted">{selectedRoom.online ? 'RoomNode connected · simulated' : 'RoomNode readings unavailable'}</span></div>
      <dl className="detail-grid">{[
        ['Temperature', formatReading(selectedRoom.snapshot?.temp, n => `${n.toFixed(1)} °C`)], ['Humidity', formatReading(selectedRoom.snapshot?.humidity, n => `${n}%`)],
        ['MQ-2 (raw ADC)', formatReading(selectedRoom.snapshot?.mq2, n => `${n} ADC`)],
        ['Flame', formatFlame(selectedRoom.snapshot?.flame)],
      ].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
      <p className="muted mt-4">{selectedRoom.status === 'insufficient' && 'One or more readings are unavailable. This room is not confirmed safe. '}MQ-2 readings are simulated, uncalibrated ADC counts.</p>
      <div className="room-trends"><Telemetry rooms={[selectedRoom]} stamp={stamp} period={period} setPeriod={setPeriod} history={history} single /></div>
      <div className="flex flex-wrap gap-2 mt-4"><Button disabled={!selectedRoom.snapshot && !testRooms[selectedRoom.id]} onClick={() => toggleFireTest(selectedRoom)}><FlaskConical size={17} />{testRooms[selectedRoom.id] ? 'Reset fire alert test' : 'Simulate fire alert'}</Button><Button variant="ghost" onClick={() => { setRoomId(null); go('Emergency alerts') }}>Open alerts <ArrowRight size={16} /></Button></div>
    </Modal>}
    {notifications && <Modal title="Notifications" description="Simulated updates for the selected building. Set your inbox preferences in Settings." close={() => { setNotifications(false); restoreFocus() }}>
      {notificationIncidents.map(item => <div className="list-row" key={item.id}><div><strong>{item.title}</strong><p>{incidentRoom(item.roomId)} · {fullDate(item.time)}</p></div><Status status={item.level} /></div>)}
      {notificationConnections.map((item, i) => <div className="list-row" key={`${item.time}-${i}`}><div><strong>{item.title}</strong><p>{fullDate(item.time)}</p></div><Radio size={17} /></div>)}
      {!notificationIncidents.length && !notificationConnections.length && <div className="empty py-8"><Bell size={22} />No updates match your inbox preferences.</div>}
      <Button className="mt-4" onClick={() => { setNotifications(false); go('Emergency alerts') }}>View all emergency alerts <ArrowRight size={16} /></Button>
    </Modal>}
    {addType && <Modal title={`Add ${addType.toLowerCase()}`} description={addType === 'Room' ? 'New rooms have no readings until you register a RoomNode in Devices and connect it to an online gateway.' : 'This location will be available in the current demo session.'} close={() => { setAddType(null); restoreFocus() }}>
      <form className="space-y-4" onSubmit={addRecord}><label className="form-field">{addType} name<input name="name" required maxLength={38} autoFocus placeholder={`Enter ${addType.toLowerCase()} name`} /></label>
        {addType === 'Room' && <label className="form-field">Room number<input name="code" required maxLength={12} placeholder="e.g. 107" /></label>}
        {formError && <p className="text-alert" role="alert">{formError}</p>}
        <Button type="submit" variant="primary"><Plus size={17} /> Add {addType.toLowerCase()}</Button>
      </form>
    </Modal>}
    {deviceType && <Modal title={`Register ${deviceType === 'Gateway' ? 'gateway' : 'RoomNode'}`} description="This device is simulated. It starts offline and is only saved for this demo session." close={() => { setDeviceType(null); restoreFocus() }}>
      <form className="space-y-4" onSubmit={registerDevice}>
        <label className="form-field">Device ID<input name="id" required maxLength={32} autoFocus placeholder={deviceType === 'Gateway' ? 'e.g. GW-02' : 'e.g. RN-07'} /></label>
        {deviceType === 'RoomNode' && <>
          <label className="form-field">Room<select name="room" required defaultValue=""><option value="" disabled>Select a room</option>{freeRooms.map(room => <option key={room.id} value={room.id}>{room.fullId} · {room.name}</option>)}</select></label>
          <label className="form-field">Gateway<select name="gateway" required defaultValue=""><option value="" disabled>Select a gateway</option>{buildingGateways.map(gateway => <option key={gateway.id} value={gateway.id}>{gateway.id} · {gateway.online ? 'Online' : 'Offline'}</option>)}</select></label>
        </>}
        {formError && <p className="text-alert" role="alert">{formError}</p>}
        <Button type="submit" variant="primary"><Plus size={17} /> Register device</Button>
      </form>
    </Modal>}
  </div>
}

function Nav({ page, go, alertCount }: { page: Page; go: (name: Page) => void; alertCount: number }) {
  return <nav className="navigation" aria-label="Main navigation">{navigation.map(group => <div className="nav-group" key={group.label}><div className="nav-label">{group.label}</div>{group.items.map(({ name, icon: Icon }) => <button key={name} title={name} aria-label={name === 'Emergency alerts' && alertCount > 0 ? `${name}, ${alertCount} open` : name} aria-current={page === name ? 'page' : undefined} className={`nav-item ${page === name ? 'nav-active' : ''}`} onClick={() => go(name)}><Icon size={18} strokeWidth={1.8} /><span className="nav-name">{name}</span>{name === 'Emergency alerts' && alertCount > 0 && <span className="nav-count">{alertCount > 99 ? '99+' : alertCount}</span>}</button>)}</div>)}</nav>
}
