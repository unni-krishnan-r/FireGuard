import { useId, useRef, useState } from 'react'
import { Activity, ArrowRight, Building2, ChevronDown, CircleAlert, DoorOpen, Droplets, Layers3, Map, Pencil, Radio, Thermometer, TriangleAlert, WifiOff } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Floor, RoomStatus, RoomView, Sample } from './monitoring'
import { average, clock, formatFlame, formatReading, makeHistory } from './monitoring'
import { fillLayout, LayoutEditor } from './layout-editor'
import type { Layout } from './layout-editor'
import { Button } from './ui'

const statusText = { normal: 'Normal', warning: 'Warning', critical: 'Critical', insufficient: 'Insufficient sensor data' }
export function Status({ status }: { status: RoomStatus }) {
  return <span className={`status status-${status}`}><i />{statusText[status]}</span>
}

export function Metrics({ rooms, active, nodeCount }: { rooms: RoomView[]; active: number; nodeCount: number }) {
  const live = rooms.filter(r => r.online)
  const temp = average(rooms.map(room => room.snapshot?.temp))?.toFixed(1)
  const tiles = [
    { title: 'Monitored rooms', value: rooms.length, icon: Building2, color: 'blue', detail: 'Across selected building' },
    { title: 'Online room nodes', value: live.length, unit: `/ ${nodeCount}`, icon: Radio, color: 'green', detail: nodeCount - live.length ? `${nodeCount - live.length} unavailable` : nodeCount ? 'All registered nodes online' : 'No room nodes registered' },
    { title: 'Active alerts', value: active, icon: TriangleAlert, color: 'red', detail: active ? 'Require attention' : 'No unacknowledged alerts' },
    { title: 'Avg. temperature', value: temp ?? '—', unit: temp ? '°C' : '', icon: Thermometer, color: 'orange', detail: temp ? 'From available sensors' : 'No readings available' },
  ]
  return <MetricTiles tiles={tiles} active={active} />
}

export function MetricTiles({tiles, active}: {tiles: {title: string; value: string | number; unit?: string; icon: typeof Radio; color: string; detail: string}[]; active: number}) {
  return <div className="metric-grid">{tiles.map(({ title, value, unit, icon: Icon, color, detail }) => <article className="panel metric" key={title}>
    <div className="flex items-center justify-between gap-2"><span className="muted font-medium">{title}</span><span className={`metric-icon tone-${color}`}><Icon size={18} strokeWidth={1.9} /></span></div>
    <div className="metric-value">{value} {unit && <span>{unit}</span>}</div>
    <div className={`text-sm ${color === 'red' && active ? 'text-alert' : 'muted'}`}>{detail}</div>
  </article>)}</div>
}

export function Telemetry({ rooms, stamp, period, setPeriod, history, single = false, elapsed = false }: { rooms: {id:string}[]; stamp: number; period: number; setPeriod: (n: number) => void; history: (Sample & {optical?:number|null})[]; single?: boolean; elapsed?: boolean }) {
  const formatTime = elapsed ? (ms: number) => '+' + (ms / 1000) + 's' : clock
  const gradientId = useId()
  const [signal, setSignal] = useState('environment')
  const showAdc = single && signal !== 'environment'
  const adcLabel = signal === 'optical' ? 'Flame' : 'MQ-2'
  const adcField = signal === 'optical' ? 'optical' : 'mq2'
  const data = makeHistory(rooms, elapsed ? Infinity : period, stamp, history)
    .map((point,i)=>({...point, optical:elapsed ? history[i]?.optical ?? null : null}))
  const hasData = data.some(point => showAdc ? point[adcField] !== null : point.temperature !== null || point.humidity !== null)
  const tempLow = Math.min(18, ...data.map(point => point.temperature ?? 18))
  const tempHigh = Math.max(34, ...data.map(point => point.temperature ?? 34))
  const humidityLow = Math.min(35, ...data.map(point => point.humidity ?? 35))
  const humidityHigh = Math.max(65, ...data.map(point => point.humidity ?? 65))
  return <section className="panel chart-panel">
    <div className="panel-head flex-wrap">
      <div className="flex items-start gap-3"><span className="section-icon"><Activity size={18} /></span><div><h2>Environmental trends</h2><p>{elapsed ? rooms[0].id + ' · source elapsed seconds' : showAdc ? 'Simulated raw ADC · not calibrated' : single ? 'Room temperature and humidity' : 'Live temperature and humidity averages'}</p></div></div>
      <div className="flex flex-wrap gap-2">
      {single && <div className="select-wrap"><select aria-label="Sensor history signal" value={signal} onChange={event => setSignal(event.target.value)}><option value="environment">Temp. &amp; humidity</option><option value="mq2">MQ-2 (raw ADC)</option>{elapsed && <option value="optical">Flame (raw ADC)</option>}</select><ChevronDown size={14} /></div>}
      {elapsed ? <span className="muted self-center">{data.length ? '+' + data[0].time/1000 + 's to +' + stamp/1000 + 's' : 'No page data'}</span> : <div className="select-wrap"><select aria-label="Sensor history time range" value={period} onChange={event => setPeriod(Number(event.target.value))}><option value={30}>Last 30 min</option><option value={60}>Last hour</option><option value={360}>Last 6 hours</option></select><ChevronDown size={14} /></div>}
      </div>
    </div>
    <div className="chart-legend">{showAdc ? <span><i className="legend-temp" />{adcLabel} (raw ADC)</span> : <><span><i className="legend-temp" />Temperature</span><span><i className="legend-humidity" />Humidity</span></>}</div>
    {hasData ? <div className="chart-area" role="group" aria-label={(elapsed ? 'Room ' : 'Simulated ') + (showAdc ? adcLabel+' raw ADC time series' : 'temperature and humidity time series')}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <AreaChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
          <defs><linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#fb894e" stopOpacity={.22} /><stop offset="100%" stopColor="#fb894e" stopOpacity={0} /></linearGradient></defs>
          <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="4 4" />
          <XAxis dataKey="time" type="number" scale={elapsed ? 'linear' : 'time'} domain={[elapsed ? Math.min(data[0].time,stamp-1) : stamp - period * 60_000, stamp]} tickCount={6} tickFormatter={formatTime} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} interval="preserveStartEnd" minTickGap={23} tickMargin={11} />
          <YAxis yAxisId="primary" width={showAdc ? 42 : 37} domain={showAdc ? [0, 'auto'] : [tempLow, tempHigh]} tickCount={5} tickFormatter={v => showAdc ? `${v}` : `${v}°`} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />
          {!showAdc && <YAxis yAxisId="humidity" orientation="right" width={40} domain={[humidityLow, humidityHigh]} tickCount={5} tickFormatter={v => `${v}%`} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }} />}
          <Tooltip labelFormatter={v => formatTime(Number(v))} contentStyle={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 10, color: 'var(--text)' }} labelStyle={{ color: 'var(--text)' }} />
          <Area yAxisId="primary" type="monotone" dataKey={showAdc ? adcField : 'temperature'} name={showAdc ? adcLabel : 'Temperature'} unit={showAdc ? ' ADC' : '°C'} stroke="var(--chart-orange)" strokeWidth={2.4} fill={`url(#${gradientId})`} isAnimationActive={false} />
          {!showAdc && <Area yAxisId="humidity" type="monotone" dataKey="humidity" name="Humidity" unit="%" stroke="var(--chart-cyan)" strokeWidth={2.2} fill="none" isAnimationActive={false} />}
        </AreaChart>
      </ResponsiveContainer>
    </div> : <div className="empty chart-area"><WifiOff size={22} />No available readings for this selection.</div>}
  </section>
}

const floorKey = Object.entries(statusText)
export function FloorPlan({ rooms, floors, floorId, onFloor, openRoom, layout, onSave, expanded = false }: { rooms: RoomView[]; floors: Floor[]; floorId: string; onFloor: (id: string) => void; openRoom: (id: string) => void; layout?: Layout; onSave?: (layout: Layout) => void; expanded?: boolean }) {
  const [editing, setEditing] = useState(false)
  const [saved, setSaved] = useState(false)
  const editId = useId()
  const editArea = useRef<HTMLDivElement>(null)
  function roomTile(room: RoomView, onClick: (id: string) => void, placement?: Layout[string], selected?: string) {
    return <button key={room.id} className={`plan-room plan-${room.status} ${placement ? 'custom-room' : ''}`}
      style={placement && { gridColumn: `${placement.column} / span ${placement.width}`, gridRow: `${placement.row} / span ${placement.height}` }}
      onClick={() => onClick(room.id)} aria-pressed={selected === undefined ? undefined : selected === room.id}
      aria-label={`${room.fullId}, ${room.name}, ${statusText[room.status]}`}><i /><span>{room.name}</span><span className="font-medium">{room.fullId}</span></button>
  }
  const renderLayout = (grid: Layout, selected?: string, onClick = openRoom) =>
    <div className="custom-plan" aria-label="Room layout">{rooms.map(room => roomTile(room, onClick, grid[room.id], selected))}</div>
  return <section className={`panel floor-panel ${expanded ? 'floor-expanded' : ''}`}>
    <div className="panel-head flex-wrap"><div className="flex items-start gap-3"><span className="section-icon"><Map size={18} /></span><div><h2>Building floor plan</h2><p>{editing ? 'Arrange rooms on this floor' : 'Select a room to view details'}</p></div></div>
      <div className="flex flex-wrap gap-2">
      <div className="select-wrap"><select aria-label="Floor" value={floorId} onChange={e => { setEditing(false); setSaved(false); onFloor(e.target.value) }} disabled={!floors.length}>{floors.length ? floors.map(floor => <option value={floor.id} key={floor.id}>{floor.name}</option>) : <option value="">No floors</option>}</select><ChevronDown size={14} /></div>
      {onSave && <Button id={editId} disabled={!rooms.length} aria-expanded={editing} onClick={() => { setEditing(!editing); setSaved(false); if (!editing) requestAnimationFrame(() => editArea.current?.querySelector('select')?.focus()) }}><Pencil size={16} />{editing ? 'Cancel editing' : 'Edit layout'}</Button>}
      </div>
    </div>
    {saved && <p className="muted px-4 pt-2" role="status">Layout saved for this demo session.</p>}
    {editing && onSave ? <div ref={editArea} className="mt-4"><LayoutEditor rooms={rooms} saved={layout} onSave={next => { onSave(next); setEditing(false); setSaved(true); requestAnimationFrame(() => document.getElementById(editId)?.focus()) }} renderPlan={(grid, roomId, select) => renderLayout(grid, roomId, select)} /></div> :
    <div className={`blueprint ${layout ? 'blueprint-custom' : ''}`}>
      <div className="plan-compass" aria-hidden="true"><span>N</span><svg width="14" height="18" viewBox="0 0 14 18"><path d="M7 1 12 15 7 12 2 15Z" fill="none" stroke="currentColor" strokeWidth="1.3" /><path d="M7 1v11" stroke="currentColor" /></svg></div>
      {rooms.length ? layout ? renderLayout(fillLayout(rooms, layout)) : <div className="plan-structure">
        {Array.from({ length: Math.ceil(rooms.length / 3) }, (_, index) => <div key={index} className="plan-row">
          {index > 0 && <div className="corridor" aria-hidden="true"><span />CORRIDOR<span /></div>}
          <div className="plan-rooms">{rooms.slice(index * 3, index * 3 + 3).map(room => roomTile(room, openRoom))}</div>
        </div>)}
      </div> : <div className="empty"><Layers3 size={22} />No rooms on this floor yet.</div>}
      {rooms.length > 0 && !layout && <div className="plan-entry" aria-hidden="true"><DoorOpen size={13} /> ENTRY</div>}
    </div>}
    <div className="plan-legend">{floorKey.map(([status, label]) => <span key={status}><i className={`dot-${status}`} />{label}</span>)}</div>
  </section>
}

export function RoomTable({ rooms, openRoom, action, all }: { rooms: RoomView[]; openRoom: (id: string) => void; action?: () => void; all?: boolean }) {
  return <section className="panel room-panel">
    <div className="panel-head flex-wrap"><div className="flex items-start gap-3"><span className="section-icon"><Layers3 size={18} /></span><div><h2>Room monitoring</h2><p>Simulated readings and risk · MQ-2 uses uncalibrated raw ADC counts</p></div></div>
      {action && <Button onClick={action}>View all rooms <ArrowRight size={16} /></Button>}
    </div>
    {rooms.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Room readings"><table>
      <thead><tr>{['Room', 'Temperature', 'Humidity', 'MQ-2 (raw ADC)', 'Flame', 'Risk status'].map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{(all ? rooms : rooms.slice(0, 6)).map(room => <tr key={room.id}>
        <th scope="row"><button className="room-link" onClick={() => openRoom(room.id)}><span className="room-icon"><DoorOpen size={16} /></span><span>{room.name}<small>{room.fullId}</small></span></button></th>
        <td><span className="table-reading"><Thermometer size={15} />{formatReading(room.snapshot?.temp, n => `${n.toFixed(1)} °C`)}</span></td>
        <td><span className="table-reading"><Droplets size={15} />{formatReading(room.snapshot?.humidity, n => `${n}%`)}</span></td>
        <td>{formatReading(room.snapshot?.mq2, n => `${n} ADC`)}</td>
        <td>{formatFlame(room.snapshot?.flame)}</td><td><Status status={room.status} /></td>
      </tr>)}</tbody>
    </table></div> : <div className="empty py-12"><CircleAlert size={22} />No rooms have been added.</div>}
  </section>
}
