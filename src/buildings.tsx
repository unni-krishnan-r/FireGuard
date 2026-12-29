import { useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'

import { Bell, Building2, Flame, LogOut, Plus, Radio } from 'lucide-react'
import { FloorPlan, Metrics, RoomTable, Status, Telemetry } from './dashboard'
import { fullDate, fullRoomId, roomStatus } from './monitoring'
import type { Building, Floor, RoomView, Sensors, Sample } from './monitoring'
import { Button, Modal } from './ui'
import './index.css'

type Role = 'owner' | 'officer' | 'occupant'
type Site = Building & { role: Role }
type Device = {
  id: string
  gatewayId: string | null
  roomId: string | null
  enabled: number
  hot: number
  online: boolean
  lastSeen: number | null
  sample?: { at: number; reading: Sensors }
}
type View = {
  cloud?: boolean
  login: string
  buildings: Site[]
  inbox: {
    confirmed: number | null
    severity: 'warning' | 'critical' | null
    building: string
    simulated: number
    failed: number
    buildingName: string
    roomName: string
    id: string
    opened: number
    resolved: number | null
  }[]
  building?: Site
  floors: Floor[]
  rooms: Pick<RoomView, 'id' | 'name' | 'floorId' | 'code'>[]
  devices: Device[]
  incidents: {
    severity: 'warning' | 'critical' | null
    id: string
    roomId: string
    opened: number
    acknowledgedBy: string | null
    resolved: number | null
  }[]
  members: { login: string; role: Role }[]
}
type Fields = Record<string, unknown>
type Result = { key?: string; building?: string; floorId?: string; deviceId?: string; code?: string }
const sessionName = 'fireguard-synthetic'
const pages = ['Monitoring', 'Locations', 'Devices', 'People', 'Incidents'] as const
type Page = (typeof pages)[number]

async function api<T>(key: string, body: Fields): Promise<T> {
  const response = await fetch('/api', {
    method: 'POST',
    credentials: 'omit',
    signal: AbortSignal.timeout(5000),
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + key },
    body: JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) throw Object.assign(new Error(data.error), { status: response.status })
  return data
}

function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark">
        <Flame size={24} />
      </span>
      <span className="brand-name">
        Fire<span>Guard</span>
        <small>BUILDING SIMULATOR</small>
      </span>
    </div>
  )
}
function Panel({ title, detail, children }: { title: string; detail: string; children: ReactNode }) {
  return (
    <section className="panel list-panel">
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          <p>{detail}</p>
        </div>
      </div>
      {children}
    </section>
  )
}
function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault()
  return Object.fromEntries(new FormData(event.currentTarget))
}
function Name({ label }: { label: string }) {
  return (
    <label className="form-field grow">
      {label}
      <input name="name" maxLength={60} required pattern=".*\S.*" />
    </label>
  )
}
const row = 'list-row setup-row flex-wrap'
const form = 'flex flex-wrap items-end gap-3'
export default function Buildings() {
  const [key, setKey] = useState(() => sessionStorage.getItem(sessionName) ?? '')
  const [register, setRegister] = useState(false)
  const [site, setSite] = useState(() => sessionStorage.getItem(sessionName + '-building') ?? '')
  const [floor, setFloor] = useState('')
  const [selected, setSelected] = useState('')
  const [view, setView] = useState<View>()
  const [page, setPage] = useState<Page>('Monitoring')
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(false)
  const [busy, setBusy] = useState(false)
  const [add, setAdd] = useState(false)
  const [revision, setRevision] = useState(0)
  const [fixture, setFixture] = useState<{ kind: string; deviceId: string; code: string }>()
  const requestId = useRef(0)
  const [history, setHistory] = useState<Sample[]>([])
  const [period, setPeriod] = useState(30)

  function switchSite(id: string, next: Page = 'Monitoring') {
    requestId.current++
    setHistory([])
    setView(undefined)
    sessionStorage.removeItem(sessionName + '-building')
    setSite(id)
    setFloor('')
    setSelected('')
    setFixture(undefined)
    setError('')
    setPage(next)
    setAdd(false)
    setRevision((n) => n + 1)
  }
  function exit() {
    setOffline(false)
    sessionStorage.removeItem(sessionName)
    setKey('')
    setRegister(false)
    switchSite('')
  }

  useEffect(() => {
    if (!key) return
    const id = ++requestId.current
    let timer: number
    async function refresh() {
      try {
        const data = await api<View>(key, { action: 'view', building: site })
        if (id !== requestId.current) return
        setOffline(false)
        if (data.building) sessionStorage.setItem(sessionName + '-building', data.building.id)
        for (const device of data.devices ?? []) {
          if (device.sample && Date.now() - device.sample.at >= 6000) {
            delete device.sample
            device.online = false
          }
        }
        const nodes = (data.devices ?? []).filter((d) => d.roomId)
        const time = nodes.reduce((latest, d) => Math.max(latest, d.sample?.at ?? 0), 0) || Date.now()
        const readings = Object.fromEntries(nodes.map((d) => [d.roomId!, d.sample?.reading ?? null]))
        setHistory((old) =>
          old.at(-1)?.time === time
            ? old
            : [...old.filter((s) => s.time < time && time - s.time <= 21600000), { time, readings }],
        )
        setView(data)
        if (data.building && !site) setSite(data.building.id)
      } catch (e) {
        if (id !== requestId.current) return
        setView(undefined)
        const status = (e as { status?: number }).status
        if (status === 401) {
          exit()
          return
        }
        if (status === 403) {
          switchSite('')
          setError('Building access changed.')
          return
        }
        setOffline(true)
      }
      if (id === requestId.current) timer = window.setTimeout(refresh, 2000)
    }
    void refresh()
    return () => {
      requestId.current++
      window.clearTimeout(timer)
    }
  }, [key, site, revision])

  async function send(action: string, fields: Fields = {}, done?: (r: Result) => void) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await api<Result>(key, { action, building: site, ...fields })
      if (result.key) {
        sessionStorage.setItem(sessionName, result.key)
        setKey(result.key)
      } else if (action === 'logout') exit()
      else if (result.building) switchSite(result.building, 'Locations')
      else {
        if (result.floorId) setFloor(result.floorId)
        done?.(result)
        setRevision((n) => n + 1)
      }
    } catch (e) {
      if (action === 'logout' || (e as { status?: number }).status === 401) exit()
      setError(
        (e as { status?: number }).status
          ? (e as Error).message
          : 'No confirmation. Check the simulator connection.',
      )
    } finally {
      setBusy(false)
    }
  }

  const warning = error && (
    <p role="alert" className="text-alert py-2">
      {error}
    </p>
  )
  if (!key)
    return (
      <main className="login-screen">
        <section className="panel login-panel">
          <Brand />
          <h1>{register ? 'Create a test account' : 'Sign in to FireGuard'}</h1>
          <p className="muted">
            Local simulation only. Use a disposable username and password. No external alerts are sent.
          </p>
          <form className="w-full grid gap-4" onSubmit={(e) => send(register ? 'register' : 'login', values(e))}>
            <label className="form-field">
              Username
              <input
                name="login"
                autoComplete="username"
                pattern="[a-zA-Z0-9_\-]{3,32}"
                required
                placeholder="3–32 letters, digits, _ or -"
              />
            </label>
            <label className="form-field">
              Password
              <input
                type="password"
                name="password"
                autoComplete={register ? 'new-password' : 'current-password'}
                minLength={12}
                maxLength={128}
                required
                placeholder="At least 12 characters"
              />
            </label>
            {warning}
            <Button disabled={busy} variant="primary">
              {register ? 'Create account' : 'Sign in'}
            </Button>
            <Button
              type="button"
              disabled={busy}
              onClick={() => {
                setError('')
                setRegister(!register)
              }}
            >
              {register ? 'Back to sign in' : 'Register a test account'}
            </Button>
          </form>
        </section>
      </main>
    )

  const building = view?.building
  const owner = building?.role === 'owner'
  const floors = view?.floors ?? []
  const floorId = floors.find((f) => f.id === floor)?.id ?? floors[0]?.id
  const devices = view?.devices ?? []
  const gateways = devices.filter((d) => !d.roomId)
  const nodes = new Map(devices.filter((d) => d.roomId).map((d) => [d.roomId, d]))
  const rooms: RoomView[] = (view?.rooms ?? []).map((room) => {
    const snapshot = nodes.get(room.id)?.sample?.reading ?? null
    return {
      ...room,
      fullId: fullRoomId(
        building!,
        floors.find((f) => f.id === room.floorId)!,
        room.code,
      ),
      temp: null,
      humidity: null,
      mq2: null,
      flame: null,
      online: !!snapshot,
      snapshot,
      status: roomStatus(snapshot),
    }
  })
  const roomName = (id: string) => {
    const room = rooms.find((r) => r.id === id)
    return room && room.fullId + ' · ' + room.name
  }
  const free = rooms.filter((r) => !nodes.has(r.id))
  const room = rooms.find((r) => r.id === selected)
  const incidents = view?.incidents ?? []
  const active = incidents.filter((i) => !i.resolved)
  function issue(kind: string) {
    void send('issue', { kind }, (r) => setFixture({ kind, deviceId: r.deviceId!, code: r.code! }))
  }
  function create(e: FormEvent<HTMLFormElement>, action: string) {
    const target = e.currentTarget
    void send(action, values(e), () => target.reset())
  }
  const createBuilding = (
    <form className={form} onSubmit={(e) => send('building', values(e))}>
      <Name label="Building name" />
      <Button variant="primary" disabled={busy}>
        Create building
      </Button>
    </form>
  )
  return (
    <>
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] px-5 py-4">
        <Brand />
        <div className="flex items-center gap-3 flex-wrap">
          <span className="simulation">Synthetic data · No dispatch</span>
          <a className="control control-outline inline-flex items-center" href="?mode=demo">
            Demo dashboard
          </a>
          {view?.cloud && <span>Firebase emulator</span>}
          <strong>{view?.login}</strong>
          <Button disabled={busy} onClick={() => send('logout')}>
            <LogOut size={16} />
            Sign out
          </Button>
        </div>
      </header>
      <main className="main max-w-7xl grid gap-5">
        {!add && warning}
        {!view && (
          <p role="status">
            {offline ? 'Simulator unavailable. Readings hidden. Retrying…' : 'Loading buildings…'}
          </p>
        )}
        {view && !building && (
          <Panel
            title="Set up your first building"
            detail="You can also ask a building owner to assign your username to an existing building."
          >
            <div className="list-row">{createBuilding}</div>
          </Panel>
        )}
        {!!view?.inbox.length && (
          <section className="panel p-4 grid gap-3" aria-label="Simulation inbox">
            {view.inbox.some((i) => !i.resolved) && (
              <strong className="text-alert flex gap-2" role="status">
                <Bell size={18} />
                Active drills
              </strong>
            )}
            {view.inbox
              .filter((i) => !i.resolved)
              .map((i) => (
                <div key={i.id} className="flex flex-wrap items-center gap-2">
                <Button
                  className="justify-start whitespace-normal text-left break-words"
                  disabled={busy}
                  onClick={() => switchSite(i.building, 'Incidents')}
                >
                  {i.failed ? 'Dry run failed | ' : i.simulated ? 'Dry run complete | ' : 'Inbox | '}
                  {i.severity?.toUpperCase()} · {i.buildingName} · {i.roomName}
                </Button>
                {i.confirmed != null ? <span>Received · {fullDate(i.confirmed)}</span> :
                  <Button disabled={busy} onClick={() => send('confirm', { building: i.building, id: i.id })}>
                    Confirm receipt
                  </Button>}
                </div>
              ))}
            {view.inbox.some((i) => i.resolved) && (
              <details>
                <summary className="cursor-pointer">
                  Resolved notifications ({view.inbox.filter((i) => i.resolved).length})
                </summary>
                {view.inbox
                  .filter((i) => i.resolved)
                  .map((i) => (
                    <div key={i.id} className={row}>
                      <div>
                        <strong>
                          {i.buildingName} · {i.roomName}
                        </strong>
                        <p>
                          Opened {fullDate(i.opened)} · Resolved {fullDate(i.resolved!)}
                        </p>
                      </div>
                      <Button disabled={busy} onClick={() => send('dismiss', { building: i.building, id: i.id })}>
                        Dismiss
                      </Button>
                    </div>
                  ))}
              </details>
            )}
          </section>
        )}
        {building && view && (
          <>
            <div className="page-head mb-0">
              <div className="min-w-0 break-words">
                <h1>{building.name}</h1>
                <p>
                  {building.code} · {building.role} · {gateways.filter((d) => d.online).length}/{gateways.length}{' '}
                  gateways online
                </p>
              </div>
              <div className="page-actions max-w-full">
                <div className="select-wrap building-select">
                  <Building2 size={16} />
                  <select
                    disabled={busy}
                    aria-label="Building"
                    value={building.id}
                    onChange={(e) => switchSite(e.target.value)}
                  >
                    {view.buildings.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.code} · {b.name}
                      </option>
                    ))}
                  </select>
                </div>
                <Button
                  disabled={busy}
                  onClick={() => {
                    setAdd(true)
                    setError('')
                  }}
                >
                  <Plus size={16} />
                  Building
                </Button>
              </div>
            </div>
            <nav className="flex flex-wrap gap-2" aria-label="Building management">
              {pages
                .filter((p) => owner || p !== 'People')
                .map((p) => (
                  <Button
                    key={p}
                    disabled={busy}
                    aria-current={page === p ? 'page' : undefined}
                    variant={page === p ? 'primary' : 'outline'}
                    onClick={() => {
                      setPage(p)
                      setError('')
                    }}
                  >
                    {p}
                    {p === 'Incidents' && active.length ? ' (' + active.length + ')' : ''}
                  </Button>
                ))}
            </nav>
            {page === 'Monitoring' && (
              <>
                <Metrics rooms={rooms} nodeCount={nodes.size} active={active.length} />
                <RoomTable rooms={rooms} openRoom={setSelected} all />
                {owner && !nodes.size && (
                  <div>
                    <Button onClick={() => setPage(rooms.length ? 'Devices' : 'Locations')}>
                      {rooms.length ? 'Pair your first devices' : 'Add floors and rooms'}
                    </Button>
                  </div>
                )}
              </>
            )}
            {page === 'Locations' && (
              <>
                {owner && (
                  <Panel
                    title="Floors and rooms"
                    detail="Each room belongs to one floor. Room numbers can repeat on different floors."
                  >
                    <div className={row}>
                      <form className={form} onSubmit={(e) => create(e, 'floor')}>
                        <Name label="Floor name" />
                        <Button disabled={busy}>Add floor</Button>
                      </form>
                    </div>
                    {floorId && (
                      <div className={row}>
                        <form className={form} key={floorId} onSubmit={(e) => create(e, 'room')}>
                          <label className="form-field">
                            Assign to floor
                            <select name="floorId" value={floorId} onChange={(e) => setFloor(e.target.value)}>
                              {floors.map((f) => (
                                <option key={f.id} value={f.id}>
                                  {f.name}
                                </option>
                              ))}
                            </select>
                          </label>
                          <Name label="Room name" />
                          <label className="form-field">
                            Room number
                            <input name="code" inputMode="numeric" required pattern="[0-9]{1,6}" maxLength={6} />
                          </label>
                          <Button variant="primary" disabled={busy}>
                            Add room
                          </Button>
                        </form>
                      </div>
                    )}
                  </Panel>
                )}
                <FloorPlan
                  rooms={rooms.filter((r) => r.floorId === floorId)}
                  floors={floors}
                  floorId={floorId ?? ''}
                  onFloor={setFloor}
                  openRoom={setSelected}
                />
              </>
            )}
            {page === 'Devices' && (
              <>
                {owner && (
                  <Panel
                    title="Device registration"
                    detail="Generate a synthetic device, then confirm its one-time pairing code. Codes expire in five minutes."
                  >
                    <div className={row}>
                      <div className="flex flex-wrap gap-2">
                        <Button disabled={busy} onClick={() => issue('gateway')}>
                          <Radio size={16} />
                          New gateway
                        </Button>
                        <Button disabled={busy || !free.length || !gateways.length} onClick={() => issue('node')}>
                          New room node
                        </Button>
                      </div>
                      <p>
                        {!gateways.length
                          ? 'Pair a gateway first.'
                          : !free.length
                            ? 'Add a free room in Locations to pair a node.'
                            : free.length + ' unassigned rooms'}
                      </p>
                    </div>
                    {fixture && (
                      <form
                        key={fixture.deviceId}
                        className={row}
                        onSubmit={(e) => send('pair', { ...fixture, ...values(e) }, () => setFixture(undefined))}
                      >
                        <div>
                          <strong>{fixture.deviceId}</strong>
                          <p>Pairing code · {fixture.code}</p>
                        </div>
                        {fixture.kind === 'node' && (
                          <>
                            <label className="form-field">
                              Gateway
                              <select required name="gatewayId">
                                {gateways.map((g) => (
                                  <option key={g.id}>{g.id}</option>
                                ))}
                              </select>
                            </label>
                            <label className="form-field">
                              Room
                              <select required name="roomId">
                                {free.map((r) => (
                                  <option key={r.id} value={r.id}>
                                    {roomName(r.id)}
                                  </option>
                                ))}
                              </select>
                            </label>
                          </>
                        )}
                        <Button disabled={busy} variant="primary">
                          Pair {fixture.kind}
                        </Button>
                      </form>
                    )}
                  </Panel>
                )}
                <Panel
                  title="Registered devices"
                  detail="Simulated power changes take effect on the next sample. Offline rooms show no readings."
                >
                  {!devices.length && <p className="list-row">No devices registered.</p>}
                  {devices.map((d) => (
                    <div className={row} key={d.id}>
                      <div>
                        <strong>
                          {d.id} · {d.online ? 'Online' : 'Offline'}
                        </strong>
                        <p>{d.roomId ? roomName(d.roomId) + ' via ' + d.gatewayId : 'Gateway'}</p>
                        <p>Last seen · {d.lastSeen == null ? 'Awaiting first contact' : fullDate(d.lastSeen)}</p>
                      </div>
                      {owner && (
                        <div className="flex gap-2 flex-wrap">
                          {d.roomId && !d.hot && (
                            <Button disabled={busy || !d.online} onClick={() => send('warning', { deviceId: d.id, value: true })}>
                              Simulate warning
                            </Button>
                          )}
                          {d.roomId && d.hot === 2 && (
                            <Button disabled={busy || !d.online} onClick={() => send('heat', { deviceId: d.id, value: true })}>
                              Escalate to critical
                            </Button>
                          )}
                          {d.roomId && (
                            <Button
                              disabled={busy || (!d.hot && !d.online)}
                              onClick={() => send('heat', { deviceId: d.id, value: !d.hot })}
                            >
                              {d.hot ? 'End drill' : 'Simulate heat'}
                            </Button>
                          )}
                          <Button
                            disabled={busy}
                            onClick={() => send('power', { deviceId: d.id, value: !d.enabled })}
                          >
                            {d.enabled ? 'Power off' : 'Power on'}
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
                </Panel>
              </>
            )}
            {page === 'People' && owner && (
              <Panel
                title="Building access"
                detail="Assign an existing username. Occupants can view this building. Officers can also acknowledge incidents."
              >
                <form className={row} onSubmit={(e) => create(e, 'member')}>
                  <label className="form-field">
                    Username
                    <input name="login" maxLength={32} required />
                  </label>
                  <label className="form-field">
                    Role
                    <select name="role">
                      <option value="occupant">Occupant</option>
                      <option value="officer">Emergency officer</option>
                    </select>
                  </label>
                  <Button disabled={busy} variant="primary">
                    Assign role
                  </Button>
                </form>
                {view.members.map((m) => (
                  <div key={m.login} className={row}>
                    <strong>
                      {m.login} · {m.role}
                    </strong>
                    {m.role !== 'owner' && (
                      <Button disabled={busy} onClick={() => send('member', { login: m.login, role: 'remove' })}>
                        Remove access
                      </Button>
                    )}
                  </div>
                ))}
              </Panel>
            )}
            {page === 'Incidents' && (
              <Panel
                title="Incident history"
                detail="Simulated heat drills. Acknowledging records a response. A fresh normal sample resolves the drill."
              >
                {!incidents.length && <p className="list-row">No incidents in this building.</p>}
                {incidents.map((i) => (
                  <div className={row} key={i.id}>
                    <div>
                      <strong>
                        {roomName(i.roomId)} · {i.resolved ? 'Resolved' : 'Active'}{i.severity && ' · Peak ' + i.severity.toUpperCase()}
                      </strong>
                      <p>
                        Opened {fullDate(i.opened)}
                        {i.resolved ? ' · Resolved ' + fullDate(i.resolved) : ''}
                      </p>
                      {i.acknowledgedBy && <p>Acknowledged by {i.acknowledgedBy}</p>}
                    </div>
                    {!i.resolved && !i.acknowledgedBy && building.role !== 'occupant' && (
                      <Button disabled={busy} onClick={() => send('ack', { id: i.id })}>
                        Acknowledge
                      </Button>
                    )}
                  </div>
                ))}
              </Panel>
            )}
            {room && (
              <Modal
                title={room.name}
                description={room.fullId + ' · ' + (nodes.get(room.id)?.id ?? 'No node assigned')}
                close={() => setSelected('')}
              >
                <Status status={room.status} />
                <p className="muted mt-3">
                  {room.snapshot
                    ? 'Last sample ' + new Date(nodes.get(room.id)!.sample!.at).toLocaleTimeString()
                    : 'No live sample'}
                </p>
                <RoomTable rooms={[room]} openRoom={setSelected} />
                <Telemetry
                  single
                  rooms={[room]}
                  history={history}
                  stamp={Date.now()}
                  period={period}
                  setPeriod={setPeriod}
                />
              </Modal>
            )}
          </>
        )}
      </main>
      {add && (
        <Modal
          title="Add building"
          description="You will own this building and manage its members."
          close={() => {
            setAdd(false)
            setError('')
          }}
        >
          {createBuilding}
          {warning}
        </Modal>
      )}
    </>
  )
}
