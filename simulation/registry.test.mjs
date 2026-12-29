import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { registry } from './registry.mjs'

import { client, signup, site, gateway, node } from './fixtures.mjs'
const status = (n) => (e) => e.status === n

test('scope, membership changes and authorization are checked for every request', async (t) => {
  const db = registry()
  t.after(() => db.close())
  const { call: a } = await signup(db, 'alice')
  const { call: b } = await signup(db, 'bob')
  const x = await site(a, 'North'),
    y = await site(b, 'South')
  assert.deepEqual(
    (await a('view')).buildings.map((b) => b.name),
    ['North'],
  )
  await assert.rejects(b('view', x.building), status(403))
  await assert.rejects(b('floor', x.building, { name: 'intrusion' }), status(403))
  await assert.rejects(a('room', x.building, { floorId: y.floorId, name: 'bad', code: '2' }), status(400))
  await assert.rejects(a('room', x.building, { floorId: x.floorId, name: 'duplicate', code: '101' }), status(409))
  await a('member', x.building, { login: 'bob', role: 'occupant' })
  assert.equal((await b('view', x.building)).members.length, 0)
  await assert.rejects(b('member', x.building, { login: 'bob', role: 'owner' }), status(403))
  await assert.rejects(b('issue', x.building, { kind: 'node' }), status(403))
  await a('member', x.building, { login: 'bob', role: 'remove' })
  await assert.rejects(b('view', x.building), status(403))
})

test('one-use pairing is atomic and bound to building, room, device and kind', async (t) => {
  let now = 1
  const db = registry(':memory:', () => now)
  t.after(() => db.close())
  const { call } = await signup(db, 'owner')
  const x = await site(call, 'North'),
    y = await site(call, 'South')
  const gx = await gateway(call, x.building),
    gy = await gateway(call, y.building)
  const { floorId } = await call('floor', x.building, { name: 'Second' })
  await call('room', x.building, { floorId, name: 'Reception', code: '101' })
  const fixture = await call('issue', x.building, { kind: 'node' })
  const args = { ...fixture, kind: 'node', gatewayId: gx, roomId: x.roomId }
  await assert.rejects(call('pair', y.building, { ...args, gatewayId: gy, roomId: y.roomId }), status(400))
  await assert.rejects(call('pair', x.building, { ...fixture, kind: 'gateway' }), status(400))
  for (const invalid of [{ gatewayId: gy }, { roomId: y.roomId }, { code: 'wrong' }])
    await assert.rejects(call('pair', x.building, { ...args, ...invalid }), status(400))
  await call('pair', x.building, args)
  await assert.rejects(call('pair', x.building, args), status(400))
  const more = await call('issue', x.building, { kind: 'node' })
  await assert.rejects(call('pair', x.building, { ...args, ...more }), status(409))
  const second = (await call('view', x.building)).rooms[1]
  await call('pair', x.building, {
    ...args,
    ...more,
    roomId: second.id,
    gatewayId: await gateway(call, x.building),
  })
  assert.equal((await call('view', x.building)).devices.length, 4)
  const old = await call('issue', x.building, { kind: 'gateway' })
  now += 300_000
  await assert.rejects(call('pair', x.building, { ...old, kind: 'gateway' }), status(400))
})

test('background samples, isolated incidents, inbox while signed out, acknowledgement, stale and reconnect', async (t) => {
  let now = 1000
  const db = registry(':memory:', () => now)
  t.after(() => db.close())
  const { call } = await signup(db, 'owner')
  const { call: officer } = await signup(db, 'officer')
  const resident = await signup(db, 'resident')
  const x = await site(call, 'North'),
    y = await site(call, 'South')
  const gx = await gateway(call, x.building)
  const deviceId = await node(call, x, gx)
  await node(call, y, await gateway(call, y.building))
  await call('member', x.building, { login: 'officer', role: 'officer' })
  await call('member', x.building, { login: 'resident', role: 'occupant' })
  await resident.call('logout')
  await call('heat', x.building, { deviceId, value: true })
  db.tick()
  db.tick()
  const { key } = await db.request(null, { action: 'login', login: 'resident', password: resident.password })
  const read = client(db, key)
  const view = await read('view', x.building)
  assert.equal(view.inbox.length, 1)
  assert.equal(view.incidents.length, 1)
  assert.equal(view.devices[1].sample.reading.temp > 38, true)
  assert.equal((await call('view', y.building)).incidents.length, 0)
  assert.doesNotMatch(JSON.stringify(view), /secret|Hash|verifier|password/)
  const { id } = view.incidents[0]
  await assert.rejects(read('dismiss', x.building, { id }), status(409))
  await assert.rejects(read('ack', x.building, { id }), status(403))
  await assert.rejects(read('confirm', y.building, { id }), status(403))
  await read('confirm', x.building, { id, login: 'officer' })
  await assert.rejects(read('confirm', x.building, { id }), status(409))
  assert.equal((await read('view')).inbox[0].confirmed, now)
  assert.equal((await officer('view')).inbox[0].confirmed, null)
  await officer('confirm', x.building, { id })
  assert.equal((await officer('view')).incidents[0].acknowledgedBy, null)
  await assert.rejects(call('ack', y.building, { id }), status(409))
  await officer('ack', x.building, { id })
  await assert.rejects(call('ack', x.building, { id }), status(409))
  await call('member', x.building, { login: 'resident', role: 'remove' })
  assert.equal((await read('view')).inbox.length, 0)
  now += 6000
  assert.equal((await call('view', x.building)).devices[1].sample, undefined)
  await call('power', x.building, { deviceId: gx, value: false })
  await call('heat', x.building, { deviceId, value: false })
  db.tick()
  assert.equal((await officer('view')).incidents[0].resolved, null)
  assert.equal((await call('view', y.building)).devices[1].online, true)
  await call('power', x.building, { deviceId: gx, value: true })
  db.tick()
  const result = await officer('view')
  assert.equal(result.devices[1].online, true)
  assert.equal(result.incidents[0].resolved, now)
  assert.equal(result.incidents[0].acknowledgedBy, 'officer')
  assert.equal(result.inbox[0].resolved, now)
  assert.equal(result.inbox[0].confirmed, 1000)
  await assert.rejects(call('confirm', x.building, { id }), status(409))
  await officer('dismiss', x.building, { id })
  assert.deepEqual((await officer('view')).inbox, [])
  assert.equal((await call('view')).inbox.length, 1)
})

test('restart preserves the registry, requires fresh login and fresh telemetry', async (t) => {
  const path = join(mkdtempSync(join(tmpdir(), 'fg-simulation-')), 'test.sqlite')
  const db = registry(path)
  const { call, key, password } = await signup(db, 'test')
  const x = await site(call, 'North')
  await node(call, x, await gateway(call, x.building))
  db.tick()
  db.close()
  const reopened = registry(path)
  t.after(() => reopened.close())
  await assert.rejects(reopened.request(key, { action: 'view' }), status(401))
  await assert.rejects(
    reopened.request(null, { action: 'login', login: 'test', password: randomUUID() }),
    status(401),
  )
  const session = await reopened.request(null, { action: 'login', login: 'test', password })
  const read = client(reopened, session.key)
  assert.equal((await read('view')).devices[1].online, false)
  reopened.tick()
  assert.equal((await read('view')).devices[1].online, true)
  await read('logout')
  await assert.rejects(read('view'), status(401))
})
