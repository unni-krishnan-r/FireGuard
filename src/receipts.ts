import registry from './demo-sessions.json' with { type: 'json' }

export type Binding = { site:string; gateway:string; demo_id:string; acquisition_id:string; environment:string; destination?:string; relay?:string; nodes:Record<string,string> }
export type Session = { site: string; session: string; stream: string; rooms: string[]; binding: Binding; fg3?:boolean }
export const sessions: Session[] = registry.map(s => ({
  ...s, binding:{...s.binding,nodes:Object.fromEntries(Object.entries(s.binding.nodes).map(([room,node])=>[room,node!]))},
  rooms:Object.keys(s.binding.nodes)
}))
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const alias = /^[a-z0-9_-]{1,48}$/i

export function matches(session: Session, value: unknown) {
  const b = value as Binding
  return !!b && b.environment === session.binding.environment && b.destination === session.binding.destination &&
    b.relay === session.binding.relay &&
    b.site === session.site && b.gateway === session.binding.gateway &&
    b.demo_id === session.binding.demo_id && b.acquisition_id === session.binding.acquisition_id &&
    !!b.nodes && Object.keys(b.nodes).length === session.rooms.length &&
    session.rooms.every(id => b.nodes[id] === session.binding.nodes[id])
}

export function validRegistry(list: Session[], environment = 'synthetic') {
  return list.length > 0 && new Set(list.flatMap(s => [s.binding.demo_id,s.binding.acquisition_id])).size === 2*list.length &&
    new Set(list.map(s => JSON.stringify([s.site, s.session]))).size === list.length &&
    list.every(s => (s.fg3 === undefined || (s.fg3 === true && (environment === 'synthetic' ||
      (environment === 'operational' && !!s.binding.destination)))) &&
      (s.binding.relay === undefined || (environment === 'operational' && s.fg3 && s.rooms.length===1 &&
        typeof s.binding.relay==='string' && /^[a-z0-9.-]+$/.test(s.binding.relay))) &&
      s.binding.environment === environment && alias.test(s.site) && s.session.trim() && alias.test(s.binding.gateway) &&
      uuid.test(s.binding.demo_id) && uuid.test(s.binding.acquisition_id) && matches(s, s.binding) &&
      new Set(Object.values(s.binding.nodes)).size === s.rooms.length && Object.values(s.binding.nodes).every(n => alias.test(n)) &&
      /^[0-9a-f]{16}$/.test(s.stream) && s.rooms.length >= 1 && s.rooms.length <= 3 &&
      new Set(s.rooms).size === s.rooms.length &&
      s.rooms.every(id => id.length <= 15 && /^B\d+-F\d+-R\d+$/.test(id)))
}

export const states = ['healthy','unknown','unavailable','disconnected','degraded'] as const
const coverageStates = ['unverified','awaiting_proof','verified','proof_expired','unavailable','disconnected',
  'legacy_unverified','clock_fault','untrusted','storage_fault','conflict']
export type RuntimeReport = {
  schema: string; binding: Binding; updated_ms: number; expires_ms: number
  detection: string; sync: string; storage: string; acquisition: string
  pending: number|null; deferred: number|null; dead: number|null
  fg3?: Record<string,{coverage:string; review:boolean}>
}

// Once a report expires, a wall-clock correction must not resurrect it in this page.
export function statusClock(wall = Date.now, elapsed = () => performance.now()) {
  let anchor = elapsed()
  let floor = wall()
  return () => {
    const next = elapsed()
    floor = Math.max(wall(), floor + Math.max(0, next - anchor))
    anchor = next
    return floor
  }
}

export function statusState(session:Session, report:RuntimeReport|undefined, confirmed:boolean, now:number) {
  if (!report || report.schema !== 'fireguard.status.v1' || !matches(session,report.binding) ||
      !Number.isSafeInteger(report.updated_ms) || report.updated_ms > now + 2000 ||
      report.expires_ms !== report.updated_ms+35000 ||
      ![report.detection,report.sync,report.storage,report.acquisition].every(v => states.some(s=>s===v)) ||
      ![report.pending,report.deferred,report.dead].every(v => v===null || (Number.isSafeInteger(v) && v>=0)))
    return 'Unavailable'
  if (session.fg3 ? !report.fg3 || Object.keys(report.fg3).length !== session.rooms.length ||
      session.rooms.some(id => !coverageStates.includes(report.fg3?.[id]?.coverage ?? '') ||
        typeof report.fg3?.[id]?.review !== 'boolean') : report.fg3 !== undefined) return 'Unavailable'
  if (now >= report.expires_ms) return 'Expired'
  if (!confirmed) return 'Disconnected'
  return 'Current'
}

export const pageSize = 60
export type Series = 'sample_room'|'state_room'|'incident'
export async function indexed(session:Session, id:string, data:Record<string, unknown>, series:Series, room?:string) {
  const event = await decodeReceipt(session,id,data)
  if (data.acquisition_id !== session.binding.acquisition_id || data.at !== event.at ||
      (series === 'incident' ? event.kind !== 'incident' || data.incident !== true :
       data[series] !== room || event.room !== room || (event.kind === 'telemetry') !== (series === 'sample_room')))
    throw Error('Index mismatch')
  return event
}

// Defensive limit on a single in-memory projection. The viewer only supplies bounded windows.
export const maxEvents = 3 * (pageSize + 1) + pageSize
const liveNotice = 'SERIAL INPUT / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY'
const notice = 'MOCK SERIAL / SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY'
const severities = ['UNKNOWN', 'NORMAL', 'WATCH', 'WARNING', 'CRITICAL']
const health = ['STARTUP', 'HEALTHY', 'DEGRADED', 'STALE', 'OFFLINE', 'RECOVERING']
const identifier = (id: unknown) => typeof id === 'string' && /^[a-f0-9]{24}$/.test(id)
type Point = { at: number; room: string }
export type Channel = 'temp'|'humidity'|'mq2'|'optical'
type Verification = {transport?:'rtdb'|'usb'; ms:number; staleMs:number; publicationMs?:number; state:Transition; faults:string[]; invalid:Channel[]}
export type Reading = Point & { kind: 'telemetry'; temp: number | null; humidity: number | null; mq2: number | null; optical: number | null; verified?:Verification }
export type Transition = Point & { kind: 'incident' | 'health' | 'severity'; severity: string; health: string; action: string; incident: string | null; caution?: string; verifiedMs?: number }

const channels = {temp:'TEMP',humidity:'HUM',mq2:'GAS',optical:'OPTICAL'}
export function measurementLabel(last:Reading|undefined, key:Channel, fresh:string) {
  const faults = last?.verified?.faults ?? []
  const prefix = channels[key]+'_'
  if (last?.verified?.invalid.includes(key) || faults.includes(prefix+'INVALID')) return 'Invalid'
  if (last?.[key] == null || faults.includes(prefix+'UNAVAILABLE')) return 'Unavailable'
  if (fresh === 'Stale' || faults.includes(prefix+'STALE')) return 'Stale'
  if (fresh !== 'Receiving') return 'Last known'
  if ((key==='mq2' || key==='optical') && (last[key]===0 || last[key]===4095)) return 'Saturated'
  return ''
}

// Interpret only known v1 reason codes. Do not render free-form source text.
export function recoveryCaution(reasons: unknown, health: string) {
  const codes = Array.isArray(reasons) ? reasons : []
  if (codes.includes('CRITICAL_EVIDENCE_UNRESOLVED')) return 'Critical evidence pending review'
  if (codes.includes('RECOVERY_PROVISIONAL')) return 'Recovery pending confirmation'
  if (codes.includes('RECOVERY_CORROBORATED')) return 'Recovery reported · continuity guarded'
  if (codes.includes('INCIDENT_CONTINUED')) return 'Prior incident continues'
  if (codes.includes('OPTICAL_POLARITY_UNKNOWN')) return 'Optical calibration required'
  if (codes.includes('OPTICAL_DIRECTION_CONFLICT')) return 'Optical response inconsistent'
  if (health === 'RECOVERING') return 'Recovery uncertain'
  return undefined
}
export type Receipt = Reading | Transition

function sensor(field: {quality: string; value: unknown} | undefined, low: number, high: number, adc = false) {
  const n = field?.value
  return field?.quality === 'valid' && typeof n === 'number' && n >= low && n <= high &&
    (!adc || Number.isInteger(n)) ? n : null
}

export async function decodeReceipt(session: Session, id: string, data: Record<string, unknown>): Promise<Receipt> {
  const {body, checksum} = data
  if (typeof body !== 'string' || !/^[a-f0-9]{64}$/.test(id)) throw Error('Invalid receipt')
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(body))
  if (Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('') !== checksum)
    throw Error('Invalid checksum')
  const {schema, stream, room, at_s: at, idempotency_key, synthetic, notice: label, kind, payload: p} = JSON.parse(body)
  const fg3 = p?.fg3
  const operational = session.binding.environment === 'operational'
  const expectedNotice = session.binding.relay ? 'FG3 GATEWAY / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY' :
    operational ? liveNotice : notice
  if (schema !== 'fireguard.proposal.v1' || stream !== session.stream || !session.rooms.includes(room) ||
      synthetic !== !operational || label !== expectedNotice || idempotency_key !== id || !Number.isFinite(at) || at < 0)
    throw Error('Unexpected event scope')
  if (session.fg3) {
    const silence = ['health','severity'].includes(kind) && ['STALE','OFFLINE'].includes(p.health) &&
      p.seq === null && ['health','state'].includes(p.action)
    const sequence = kind === 'telemetry' ? p.sequence : p.seq
    if (session.binding.relay ? !['rtdb','usb'].includes(fg3?.transport) : fg3?.transport!==undefined)
      throw Error('Unexpected gateway transport')
    if (!fg3 || (silence ? fg3.verified_ms !== null :
        !Number.isInteger(sequence) || sequence < 1 || sequence > 4294967295 ||
        !Number.isSafeInteger(fg3.verified_ms) || fg3.verified_ms <= 0 || fg3.verified_ms > 8640000000000000))
      throw Error('Invalid FG3 origin')
  } else if (fg3 !== undefined) throw Error('Unexpected FG3 receipt')
  if (kind === 'telemetry') {
    const f = p.fields
    if (!f || typeof f!=='object' || Array.isArray(f)) throw Error('Invalid sensor fields')
    const reading:Reading = {kind, at, room, temp: sensor(f.temperature_c, -40, 80), humidity: sensor(f.humidity_pct, 0, 100),
      mq2: sensor(f.mq2_adc, 0, 4095, true), optical: sensor(f.flame_adc, 0, 4095, true)}
    if (fg3) {
      const {severity,health:quality,incident,recovery,faults,stale_ms} = fg3
      // A receiver restart discards the clean streak but retains the active peak.
      const pendingRecovery = recovery === 'provisional' || recovery === 'requalifying'
      if (!severities.includes(severity) || !health.includes(quality) ||
          (['WATCH','WARNING','CRITICAL'].includes(severity) ? !identifier(incident) : incident !== null) ||
          !Number.isSafeInteger(stale_ms) || stale_ms <= 0 ||
          (pendingRecovery ? quality !== 'RECOVERING' || !identifier(incident) :
            !['none','continuity_guard'].includes(recovery)) || !Array.isArray(faults) ||
          faults.some(code => typeof code !== 'string' ||
            !/^(TEMP|HUM|GAS|OPTICAL)_(INVALID|UNAVAILABLE|STALE|SATURATED|STUCK|POLARITY_UNKNOWN|DIRECTION_CONFLICT)$/.test(code)))
        throw Error('Invalid FG3 decision')
      const caution = pendingRecovery ? 'Recovery pending confirmation' :
        recovery === 'continuity_guard' ? 'Recovery reported · continuity guarded' : recoveryCaution(faults,quality)
      const fields = {temp:f.temperature_c,humidity:f.humidity_pct,mq2:f.mq2_adc,optical:f.flame_adc}
      const invalid = (Object.keys(fields) as Channel[]).filter(key =>
        fields[key] && fields[key].quality !== 'unavailable' && reading[key] === null)
      reading.verified = {transport:fg3.transport, ms:fg3.verified_ms, staleMs:stale_ms, faults, invalid,
        ...(fg3.transport==='rtdb' && fg3.publication_ms===20000 ? {publicationMs:20000} : {}),
        state:{at, room, kind:'health', severity, health:quality, action:'state', incident, caution}}
    }
    return reading
  }
  if (!['incident', 'health', 'severity'].includes(kind) || !severities.includes(p.severity) ||
      !health.includes(p.health) || p.room !== room || p.at_s !== at || !identifier(p.transition_id) ||
      (p.incident_id !== null && !identifier(p.incident_id)) ||
      (kind === 'incident' && (!p.incident_id || !['open','escalate','close'].includes(p.action))))
    throw Error('Invalid transition')
  return {kind, at, room, severity: p.severity, health: p.health, action: p.action, incident: p.incident_id,
    verifiedMs: fg3?.verified_ms ?? undefined,
    caution: recoveryCaution(p.reasons, p.health)}
}

export function project(session: Session, receipts: Iterable<Receipt>) {
  const ordered = Array.from(receipts).sort((a,b) => a.at - b.at)
  if (ordered.length > maxEvents) throw Error('Incomplete session')
  const rooms = session.rooms.map(id => {
    const history: Reading[] = []
    let state: Transition | undefined
    for (const event of ordered) {
      if (event.room !== id) continue
      if (event.kind === 'telemetry') {
        if (history[history.length - 1]?.at === event.at) throw Error('Ambiguous reading')
        history.push(event)
      } else {
        if (state?.at === event.at && (state.severity !== event.severity || state.health !== event.health ||
            state.incident !== event.incident || state.action !== event.action ||
            state.caution !== event.caution)) throw Error('Ambiguous state')
        state = event
      }
    }
    const last: Reading | undefined = history[history.length - 1]
    const decision = last?.verified?.state
    if (decision && state && decision.at === state.at &&
        (decision.severity !== state.severity || decision.health !== state.health ||
         decision.incident !== (state.action === 'close' ? null : state.incident)))
      throw Error('Inconsistent FG3 decision')
    if (decision && (!state || decision.at > state.at)) state = decision
    return {id, history, last, state, active: state && state.action !== 'close' ? state.incident : null}
  })
  const incidents = ordered.filter((e): e is Transition => e.kind === 'incident').reverse()
  return {rooms, incidents}
}

export function verifiedFreshness(last:Reading|undefined, state:Transition|undefined, now:number,
                                  report:RuntimeReport|undefined) {
  if (!last?.verified) return 'Unavailable'
  const {ms,staleMs} = last.verified
  if (ms > now + 2000) return 'Clock error'
  if (!report || now - ms >= staleMs || state?.health === 'STALE' || state?.health === 'OFFLINE' ||
      (state && state.at > last.at)) return 'Stale'
  const link = report.fg3?.[last.room]
  if (link?.review) return 'Review required'
  if (report.acquisition === 'disconnected' || link?.coverage === 'disconnected') return 'Disconnected'
  if (link?.coverage !== 'verified') return 'Unverified'
  return 'Receiving'
}

export function sensorHealth(health: string | undefined, historical: boolean) {
  if (!health) return 'Unavailable'
  return historical ? 'Last known · ' + health : health
}

export function freshness(at: number | undefined, advanced: number | undefined, now: number, confirmed: boolean, initial: number) {
  if (at === undefined) return 'Unavailable'
  if (!confirmed || now - (advanced ?? initial) >= 10000) return 'Stale'
  return advanced === undefined ? 'Age unknown' : 'Receiving'
}
