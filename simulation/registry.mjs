import { randomBytes, randomUUID, hash, scrypt, timingSafeEqual } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { promisify } from 'node:util'
import { deliveryWorker } from './notifications.mjs'
import { reading, roomStatus, fullRoomId } from '../src/monitoring.ts'

const derive = promisify(scrypt)
const digest = (value) => hash('sha256', value)
const token = () => randomBytes(32).toString('hex')
export class RequestError extends Error {
  constructor(message, status = 400) {
    super(message)
    this.status = status
  }
}
function requireValue(condition, message = 'Invalid request.', status) {
  if (!condition) throw new RequestError(message, status)
}
function field(value, pattern = /^[^\x00-\x1f]{1,60}$/u) {
  requireValue(typeof value === 'string' && pattern.test(value.trim()), 'Check the required fields.')
  return value.trim()
}
function account(value) {
  return field(value, /^[a-zA-Z0-9_-]{3,32}$/).toLowerCase()
}

export function registry(path = ':memory:', now = Date.now, cloud = null) {
  if (cloud && path !== ':memory:') throw Error('Emulator requires disposable storage')
  const db = new DatabaseSync(path)
  db.exec(readFileSync(new URL('./schema.sql', import.meta.url), 'utf8'))
  const query = (sql) => db.prepare(sql)
  const one = (sql, ...args) => query(sql).get(...args)
  const all = (sql, ...args) => query(sql).all(...args)
  const run = (sql, ...args) => query(sql).run(...args)
  function transaction(fn) {
    db.exec('BEGIN IMMEDIATE')
    try {
      const result = fn()
      db.exec('COMMIT')
      return result
    } catch (error) {
      db.exec('ROLLBACK')
      if (error.errcode === 2067 || error.errcode === 1555)
        throw new RequestError('Already registered. Choose a different name, number or device.', 409)
      throw error
    }
  }

  const sessions = new Map()
  async function authenticate({ action, login, password }) {
    login = account(login)
    requireValue(
      typeof password === 'string' && password.length >= 12 && password.length <= 128,
      'Use a disposable password of 12–128 characters.',
    )
    if (cloud) {
      const identity = await cloud.login(login, password, action === 'register')
      const user = one('SELECT salt FROM accounts WHERE login=?', login)
      if (user) requireValue(user.salt === identity.localId, 'Account mismatch.', 403)
      else run('INSERT INTO accounts VALUES(?,?,?)', login, identity.localId, Buffer.alloc(0))
      const key = token()
      sessions.set(key, { login, identity, expires: now() + Number(identity.expiresIn) * 1000 - 30000 })
      return { key }
    }
    const row = one('SELECT * FROM accounts WHERE login=?', login)
    const salt = row?.salt ?? token()
    const verifier = await derive(password, salt, 32, { N: 32768, r: 8, p: 3, maxmem: 64 * 1024 * 1024 })
    if (action === 'register') {
      transaction(() => run('INSERT INTO accounts VALUES(?,?,?)', login, salt, verifier))
    } else {
      requireValue(row && timingSafeEqual(row.verifier, verifier), 'Incorrect username or password.', 401)
    }
    const key = token()
    sessions.set(key, { login, expires: now() + 8 * 3600_000 })
    return { key }
  }

  const live = new Map()
  const online = (id) => {
    const age = now() - live.get(id)?.at
    return age >= 0 && age < 6000
  }
  function snapshot(login, requested) {
    const buildings = all(
      `SELECT b.id,b.name,'B'||b.number AS code,m.role FROM buildings b
      JOIN members m ON b.id=m.building WHERE m.login=? ORDER BY b.number`,
      login,
    )
    const inbox = all(
      `SELECT i.building,i.id,i.opened,i.resolved,EXISTS(SELECT 1 FROM deliveries d WHERE d.incident=i.id AND d.login=x.login
        AND d.transition=CASE WHEN i.resolved IS NULL THEN 'open' ELSE 'resolved' END
        AND d.simulatedAt IS NOT NULL) AS simulated,
        EXISTS(SELECT 1 FROM deliveries d WHERE d.incident=i.id AND d.login=x.login AND d.attempts>=6
          AND d.simulatedAt IS NULL AND d.transition=CASE WHEN i.resolved IS NULL THEN 'open' ELSE 'resolved' END) AS failed,
        b.name AS buildingName,r.name AS roomName,
        (SELECT severity FROM incident_peaks WHERE incident=i.id) AS severity,
        (SELECT confirmed FROM personal_receipts WHERE incident=i.id AND login=x.login) AS confirmed
      FROM inbox x JOIN incidents i ON i.id=x.incident JOIN buildings b ON b.id=i.building
      JOIN rooms r ON r.id=i.roomId WHERE x.login=? ORDER BY i.resolved IS NULL DESC,i.opened DESC`,
      login,
    )
    const building = requested ? buildings.find((b) => b.id === requested) : buildings[0]
    const base = { login, buildings, inbox }
    if (!building) {
      requireValue(!requested, 'Building unavailable.', 403)
      return base
    }
    const { id, role } = building
    const floors = all(
      'SELECT id,name,code,building AS buildingId FROM floors WHERE building=? ORDER BY rowid',
      id,
    )
    const rooms = all('SELECT id,name,code,floorId FROM rooms WHERE building=? ORDER BY rowid', id)
    const devices = all(
      `SELECT d.id,d.gatewayId,d.roomId,f.enabled,f.hot,
        (SELECT sampled FROM sample_heads WHERE node=d.id) AS lastSeen FROM devices d
      JOIN fixtures f ON f.id=d.id WHERE d.building=? ORDER BY d.rowid`,
      id,
    )
    for (const device of devices) {
      device.online = online(device.id) && (!device.gatewayId || online(device.gatewayId))
      if (device.online && device.roomId) device.sample = live.get(device.id)
    }
    const incidents = all(
      `SELECT id,roomId,opened,resolved,acknowledgedBy,
        (SELECT severity FROM incident_peaks WHERE incident=incidents.id) AS severity FROM incidents
      WHERE building=? AND (resolved IS NULL OR id IN
        (SELECT id FROM incidents WHERE building=? AND resolved IS NOT NULL ORDER BY opened DESC LIMIT 100))
      ORDER BY resolved IS NULL DESC,opened DESC`,
      id,
      id,
    )
    const members = role === 'owner' ? all('SELECT login,role FROM members WHERE building=?', id) : []
    return { ...base, building, floors, rooms, devices, incidents, members }
  }

  function change(login, data) {
    const { action, building, kind } = data
    const id = randomUUID()
    if (action === 'building') {
      run('INSERT INTO buildings(id,name) VALUES(?,?)', id, field(data.name))
      run("INSERT INTO members VALUES(?,?,'owner')", id, login)
      return { building: id }
    }
    const role = one('SELECT role FROM members WHERE building=? AND login=?', field(building), login)?.role
    if (role && action === 'confirm') {
      requireValue(
        run(
          `INSERT OR IGNORE INTO personal_receipts
           SELECT x.building,x.login,x.incident,? FROM inbox x JOIN incidents i ON i.id=x.incident
           WHERE x.building=? AND x.login=? AND x.incident=? AND i.resolved IS NULL`,
          now(), building, login, field(data.id),
        ).changes,
        'Notification unavailable or already acknowledged.',
        409,
      )
      return {}
    }
    if (role && action === 'dismiss') {
      requireValue(
        run(
          `DELETE FROM inbox WHERE building=? AND login=? AND incident=?
        AND EXISTS (SELECT 1 FROM incidents WHERE id=inbox.incident AND resolved IS NOT NULL)`,
          building,
          login,
          field(data.id),
        ).changes,
        'Only your resolved notifications can be dismissed.',
        409,
      )
      return {}
    }
    requireValue(role === 'owner' || (role === 'officer' && action === 'ack'), 'Access denied.', 403)
    switch (action) {
      case 'floor': {
        const code = one("SELECT 'F'||(count(*)+1) AS code FROM floors WHERE building=?", building).code
        run('INSERT INTO floors VALUES(?,?,?,?)', id, building, field(data.name), code)
        return { floorId: id }
      }
      case 'room': {
        const floor = one('SELECT id,code FROM floors WHERE building=? AND id=?', building, field(data.floorId))
        requireValue(floor, 'Select a floor in this building.')
        const code = field(data.code, /^[0-9]{1,6}$/)
        const site = one("SELECT 'B'||number AS code FROM buildings WHERE id=?", building)
        requireValue(fullRoomId(site, floor, code).length <= 15, 'Choose a shorter room number for FG3.')
        run('INSERT INTO rooms VALUES(?,?,?,?,?)', id, building, floor.id, field(data.name), code)
        break
      }
      case 'member': {
        const target = account(data.login)
        requireValue(
          target !== login && ['occupant', 'officer', 'remove'].includes(data.role),
          'Invalid assignment.',
        )
        requireValue(one('SELECT 1 FROM accounts WHERE login=?', target), 'Register that account first.')
        if (data.role === 'remove') run('DELETE FROM members WHERE building=? AND login=?', building, target)
        else
          run(
            `INSERT INTO members VALUES(?,?,?) ON CONFLICT(building,login)
          DO UPDATE SET role=excluded.role`,
            building,
            target,
            data.role,
          )
        break
      }
      case 'issue': {
        requireValue(['gateway', 'node'].includes(kind))
        run('DELETE FROM fixtures WHERE pairingHash IS NOT NULL AND expires<=?', now())
        const deviceId = (kind === 'gateway' ? 'GW-' : 'RN-') + randomBytes(5).toString('hex').toUpperCase()
        const code = randomBytes(12).toString('hex')
        run(
          `INSERT INTO fixtures(id,building,kind,secret,pairingHash,expires)
          VALUES(?,?,?,?,?,?)`,
          deviceId,
          building,
          kind,
          token(),
          digest(code),
          now() + 300_000,
        )
        return { deviceId, code }
      }
      case 'pair': {
        const device = one(
          `SELECT id,secret FROM fixtures WHERE id=? AND building=? AND kind=?
          AND pairingHash=? AND expires>?`,
          field(data.deviceId),
          building,
          field(kind),
          digest(field(data.code)),
          now(),
        )
        requireValue(device, 'Invalid, used or expired pairing code.')
        let gateway = null,
          room = null
        if (kind === 'node') {
          gateway = field(data.gatewayId)
          room = field(data.roomId)
          requireValue(
            one('SELECT 1 FROM devices WHERE building=? AND id=? AND roomId IS NULL', building, gateway) &&
              one('SELECT 1 FROM rooms WHERE building=? AND id=?', building, room),
            'Choose a gateway and room in this building.',
          )
        } else requireValue(!data.gatewayId && !data.roomId)
        run('INSERT INTO devices VALUES(?,?,?,?,?)', device.id, building, digest(device.secret), gateway, room)
        run('UPDATE fixtures SET pairingHash=NULL WHERE id=?', device.id)
        break
      }
      case 'power':
      case 'warning':
      case 'heat': {
        const device = field(data.deviceId)
        const row = one('SELECT roomId FROM devices WHERE id=? AND building=?', device, building)
        requireValue(row && typeof data.value === 'boolean', 'Unknown device or value.')
        if (action === 'heat' || action === 'warning') {
          requireValue(row.roomId, 'Select a room node.')
          run('UPDATE fixtures SET hot=? WHERE id=?', data.value ? (action === 'warning' ? 2 : 1) : 0, device)
        } else {
          run('UPDATE fixtures SET enabled=? WHERE id=?', Number(data.value), device)
          live.delete(device)
          for (const child of all('SELECT id FROM devices WHERE gatewayId=?', device)) live.delete(child.id)
        }
        break
      }
      case 'ack':
        requireValue(
          run(
            `UPDATE incidents SET acknowledgedBy=? WHERE building=? AND id=?
          AND resolved IS NULL AND acknowledgedBy IS NULL`,
            login,
            building,
            field(data.id),
          ).changes,
          'Incident unavailable or already acknowledged.',
          409,
        )
        break
      default:
        throw new RequestError('Unknown action.')
    }
    return {}
  }

  // Synthetic transport only. Never accept a building, room or incident from the sender.
  const notifications = deliveryWorker(db, now)
  const route = query(
    'SELECT d.* FROM devices d JOIN fixtures f ON d.id=f.id WHERE d.id=? AND credentialHash=? AND f.enabled=1',
  )
  const current = query('SELECT id FROM incidents WHERE roomId=? AND resolved IS NULL')
  function heartbeat(id, secret, sample, gatewayId = null, at = now()) {
    const device = route.get(id, digest(secret))
    if (!device || device.gatewayId !== gatewayId || (gatewayId && !online(gatewayId))) return false
    const advanced = run(
      `INSERT INTO sample_heads VALUES(?,?) ON CONFLICT(node)
        DO UPDATE SET sampled=excluded.sampled WHERE sampled<excluded.sampled`,
      id, at,
    )
    if (device.roomId) {
      if (!advanced.changes) return false
      const active = current.get(device.roomId)
      const status = roomStatus(sample)
      if (!active && (status === 'warning' || status === 'critical')) {
        const incident = randomUUID()
        run(
          'INSERT INTO incidents(id,building,roomId,opened) VALUES(?,?,?,?)',
          incident,
          device.building,
          device.roomId,
          at,
        )
        run('INSERT INTO incident_peaks VALUES(?,?)', incident, status)
        run('INSERT INTO inbox SELECT building,login,? FROM members WHERE building=?', incident, device.building)
        notifications.queue(incident, 'open')
      } else if (active && status === 'critical') {
        run("UPDATE incident_peaks SET severity='critical' WHERE incident=? AND severity='warning'", active.id)
      } else if (active && status === 'normal') {
        run('UPDATE incidents SET resolved=? WHERE id=?', at, active.id)
        notifications.queue(active.id, 'resolved')
      }
    }
    live.set(id, { at, reading: sample })
    return true
  }

  // Trusted process boundary for synthetic adapters only. Never expose this as a viewer action.
  // Route from both paired credentials. A sender cannot choose the site, room or risk state.
  function ingest(auth, packet) {
    const { gatewayId, gatewaySecret, nodeId, nodeSecret } = auth
    const { at, temp, humidity, mq2, flame } = packet
    const age = now() - at
    const valid = (v, min, max) => v === null || (Number.isFinite(v) && v >= min && v <= max)
    if (
      ![gatewayId, gatewaySecret, nodeId, nodeSecret].every((v) => typeof v === 'string') ||
      !Number.isSafeInteger(at) ||
      age < 0 ||
      age >= 6000 ||
      !valid(temp, -40, 80) ||
      !valid(humidity, 0, 100) ||
      !valid(mq2, 0, 4095) ||
      (mq2 !== null && !Number.isInteger(mq2)) ||
      (flame !== null && typeof flame !== 'boolean') ||
      Object.keys(packet).some((k) => !['at', 'temp', 'humidity', 'mq2', 'flame'].includes(k))
    )
      return false
    const gateway = route.get(gatewayId, digest(gatewaySecret))
    if (!gateway || gateway.roomId || !online(gatewayId)) return false
    return heartbeat(nodeId, nodeSecret, { temp, humidity, mq2, flame }, gatewayId, at)
  }
  const sources = query(`SELECT f.id,f.kind,f.secret,f.hot,d.gatewayId,g.secret gatewaySecret FROM fixtures f
    JOIN devices d ON d.id=f.id LEFT JOIN fixtures g ON g.id=d.gatewayId
    WHERE f.pairingHash IS NULL AND f.enabled=1 ORDER BY f.kind`)
  function tick() {
    for (const [key, session] of sessions) if (session.expires <= now()) sessions.delete(key)
    transaction(() => {
      for (const device of sources.all()) {
        const sample =
          device.kind === 'gateway'
            ? null
            : reading(
                {
                  code: device.id,
                  temp: device.hot === 2 ? 34 : device.hot ? 45 : 24,
                  humidity: 50,
                  mq2: 410,
                  flame: false,
                },
                true,
                Math.floor(now() / 2000),
              )
        if (!sample) heartbeat(device.id, device.secret, null)
        else
          ingest(
            {
              gatewayId: device.gatewayId,
              gatewaySecret: device.gatewaySecret,
              nodeId: device.id,
              nodeSecret: device.secret,
            },
            { at: now(), ...sample },
          )
      }
    })
  }
  let dirty = true
  async function publish() {
    if (!dirty) return
    const documents = new Map()
    for (const { login, uid } of all('SELECT login,salt AS uid FROM accounts')) {
      const { buildings, inbox } = snapshot(login)
      documents.set(uid, { login, buildings, inbox })
      for (const site of buildings) {
        const { login: _, buildings: __, inbox: ___, ...details } = snapshot(login, site.id)
        documents.set(uid + '/sites/' + site.id, details)
      }
    }
    await cloud.sync(documents)
    dirty = false
  }
  async function request(key, data) {
    requireValue(data && typeof data === 'object' && !Array.isArray(data))
    if (['register', 'login'].includes(data.action)) return authenticate(data)
    const session = sessions.get(key)
    requireValue(session && session.expires > now(), 'Sign in again.', 401)
    if (data.action === 'logout') {
      sessions.delete(key)
      return {}
    }
    if (data.action === 'view' && cloud) {
      const { building } = snapshot(session.login, data.building)
      await publish()
      return cloud.view(session.identity, building?.id)
    }
    if (data.action === 'view') return snapshot(session.login, data.building)
    return transaction(() => change(session.login, data))
  }
  // Serialize the emulator writer and its reads, including revocations and retries.
  let pending = Promise.resolve()
  function enqueue(task) {
    const result = pending.then(task)
    pending = result.catch(() => {})
    return result
  }
  return {
    request: cloud
      ? (key, data) =>
          enqueue(async () => {
            const result = await request(key, data)
            if (data.action !== 'view' && data.action !== 'logout') {
              dirty = true
              await publish()
            }
            return result
          })
      : request,
    tick: cloud
      ? () =>
          enqueue(() => {
            tick()
            dirty = true
            return publish()
          })
      : tick,
    ingest: (auth, packet) => {
      const accept = () => transaction(() => ingest(auth, packet))
      return cloud
        ? enqueue(async () => {
            const accepted = accept()
            dirty = true
            await publish()
            return accepted
          })
        : accept()
    },
    deliver: cloud
      ? () =>
          enqueue(async () => {
            await notifications.drain()
            dirty = true
          })
      : notifications.drain,
    close: () => db.close(),
  }
}
