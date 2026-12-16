export type Building = { id: string; name: string; code: string }
export type Floor = { id: string; buildingId: string; name: string; code: string }
export type Sensors = { temp: number | null; humidity: number | null; mq2: number | null; flame: boolean | null }
export type Room = { id: string; floorId: string; name: string; code: string } & Sensors
export type Gateway = { id: string; buildingId: string; online: boolean }
export type RoomNode = { id: string; roomId: string; gatewayId: string; online: boolean }
export type Incident = { id: string; roomId: string; title: string; level: 'critical' | 'warning'; time: number; acknowledged: boolean }
export type RoomStatus = 'normal' | 'warning' | 'critical' | 'insufficient'

export const initialBuildings: Building[] = [{ id: 'hq', name: 'Headquarters', code: 'B1' }]
export const initialFloors: Floor[] = [{ id: 'f1', buildingId: 'hq', name: 'Floor 01', code: 'F1' }, { id: 'f2', buildingId: 'hq', name: 'Floor 02', code: 'F2' }]
export const initialGateways: Gateway[] = [{ id: 'GW-01', buildingId: 'hq', online: true }]
export const initialRooms: Room[] = [
  { id: 'r1', floorId: 'f1', name: 'Reception', code: '101', temp: 23.4, humidity: 48, mq2: 402, flame: false },
  { id: 'r2', floorId: 'f1', name: 'Open Office', code: '102', temp: 24.1, humidity: 52, mq2: 476, flame: false },
  { id: 'r3', floorId: 'f1', name: 'Server Room', code: '103', temp: 39.8, humidity: 38, mq2: 2725, flame: false },
  { id: 'r4', floorId: 'f1', name: 'Meeting Room', code: '104', temp: 22.6, humidity: 46, mq2: 359, flame: false },
  { id: 'r5', floorId: 'f1', name: 'Kitchen', code: '105', temp: 26.2, humidity: 57, mq2: 1550, flame: false },
  { id: 'r6', floorId: 'f1', name: 'Storage', code: '106', temp: 21.5, humidity: 44, mq2: 332, flame: false },
]
export const initialNodes: RoomNode[] = initialRooms.map((room, i) => ({ id: `RN-0${i + 1}`, roomId: room.id, gatewayId: 'GW-01', online: i < 5 }))
export const fullRoomId = (building: Building, floor: Floor, code: string) => `${building.code}-${floor.code}-R${code}`
export const nodeOnline = (node: RoomNode | undefined, gateways: Gateway[]) =>
  Boolean(node?.online && gateways.some(gateway => gateway.id === node.gatewayId && gateway.online))

export function seedIncidents(now: number): Incident[] {
  return [
    { id: 'a1', roomId: 'r3', title: 'High temperature and MQ-2 reading', level: 'critical', time: now - 6 * 60_000, acknowledged: false },
    { id: 'a2', roomId: 'r5', title: 'Elevated MQ-2 reading', level: 'warning', time: now - 18 * 60_000, acknowledged: false },
  ]
}

// The UI consumes nullable snapshots. A live adapter can replace this simulator
// with FastAPI snapshots and timestamps without changing the display rules.
export function reading(room: Room, online: boolean, tick: number): Sensors | null {
  if (!online) return null
  const seed = Array.from(room.code).reduce((sum, character) => sum + character.charCodeAt(0), 0)
  const wave = tick === 0 ? 0 : Math.sin(tick * 0.71 + seed)
  return {
    temp: finite(room.temp) ? Math.round((room.temp + wave * 0.45) * 10) / 10 : null,
    humidity: finite(room.humidity) ? Math.round(room.humidity + wave * 1.2) : null,
    mq2: finite(room.mq2) ? Math.max(0, Math.round(room.mq2 + wave * 24)) : null,
    flame: room.flame,
  }
}

export const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
export const formatReading = (value: unknown, format: (n: number) => string) => finite(value) ? format(value) : 'Unavailable'
export const formatFlame = (value: unknown) => value === true ? 'Detected' : value === false ? 'Not detected' : 'Unavailable'

export function roomStatus(snapshot: Sensors | null): RoomStatus {
  if (!snapshot) return 'insufficient'
  const { temp, humidity, mq2, flame } = snapshot
  // Raw ADC thresholds are illustrative for the simulator, not calibrated safety limits.
  if (flame === true || (finite(mq2) && mq2 >= 2400) || (finite(temp) && temp >= 38)) return 'critical'
  if (!finite(temp) || !finite(humidity) || !finite(mq2) || typeof flame !== 'boolean') return 'insufficient'
  if (mq2 >= 1200 || temp >= 32) return 'warning'
  return 'normal'
}

export type RoomView = Room & { fullId: string; online: boolean; snapshot: Sensors | null; status: RoomStatus }
type Snapshot = ReturnType<typeof reading>
export type Sample = { time: number; readings: Record<string, Snapshot> }
export function seedHistory(stamp: number): Sample[] {
  const offsets = [0, -.5, .1, -.35, .25, .05, .6, 1.5, .85, 2.1, 1.4, 2.55, 1.8, 2.2, 2, 2.65, 2.15]
  return Array.from({ length: 96 }, (_, i) => {
    const offset = offsets[i % offsets.length]
    return { time: stamp - (96 - i) * 225_000, readings: Object.fromEntries(initialRooms.map(room => {
      const snapshot = reading(room, nodeOnline(initialNodes.find(node => node.roomId === room.id), initialGateways), 0)
      return [room.id, snapshot ? {
        ...snapshot,
        temp: snapshot.temp === null ? null : snapshot.temp + (offset - 2.15) * 1.3,
        humidity: snapshot.humidity === null ? null : snapshot.humidity + Math.sin(i * 1.6) * 2 - offset * 1.4 + 2,
        mq2: snapshot.mq2 === null ? null : Math.round(snapshot.mq2 + Math.sin(i * 1.6) * 28),
      } : null]
    })) }
  })
}

export const average = (values: unknown[]) => {
  const available = values.filter(finite)
  return available.length ? available.reduce((sum, value) => sum + value, 0) / available.length : null
}

export function makeHistory(rooms: {id:string}[], period: number, stamp: number, history: Sample[]) {
  return history.filter(sample => sample.time >= stamp - period * 60_000).map(sample => {
    const readings = rooms.map(room => sample.readings[room.id])
    const temp = average(readings.map(value => value?.temp))
    const humidity = average(readings.map(value => value?.humidity))
    const mq2 = average(readings.map(value => value?.mq2))
    return {
      time: sample.time,
      temperature: temp === null ? null : Number(temp.toFixed(1)),
      humidity: humidity === null ? null : Math.round(humidity),
      mq2: mq2 === null ? null : Math.round(mq2),
    }
  })
}

export const clock = (date: number) => new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hour12: false }).format(date)
export const fullDate = (date: number) => new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
