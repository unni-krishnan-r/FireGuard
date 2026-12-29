import assert from 'node:assert/strict'
import { registry } from './registry.mjs'
import { emulator, project } from './firebase.mjs'
import { signup, site, gateway, node } from './fixtures.mjs'

const cloud = emulator()
const db = registry(':memory:', Date.now, cloud)
const a = await signup(db, 'alice'),
  b = await signup(db, 'bob'),
  c = await signup(db, 'officer')
const north = await site(a.call, 'North'),
  south = await site(b.call, 'South')
const x = north.building,
  y = south.building
const gx = await gateway(a.call, x),
  gy = await gateway(b.call, y)
const nx = await node(a.call, north, gx)
await node(b.call, south, gy)
await assert.rejects(node(a.call, north, gy), { status: 400 })
await a.call('member', x, { login: 'officer', role: 'officer' })
await a.call('member', x, { login: 'bob', role: 'occupant' })
await a.call('heat', x, { deviceId: nx, value: true })
await db.tick()
await db.deliver()
const view = await c.call('view', x)
assert(view.cloud && view.devices[1].sample.reading.temp > 40)
assert.equal(view.building.role, 'officer')
assert.equal(view.inbox.length, 1)
assert.equal(view.inbox[0].simulated, 1)
const id = view.inbox[0].id
await assert.rejects(b.call('ack', x, { id }), { status: 403 })
await c.call('ack', x, { id })
assert.equal((await a.call('view', x)).incidents[0].acknowledgedBy, 'officer')
const other = await b.call('view', y)
assert(other.devices[1].sample.reading.temp < 30 && !other.incidents.length)
await assert.rejects(c.call('view', y), { status: 403 })
const officer = await cloud.login('officer', c.password, false)
const alice = await cloud.login('alice', a.password, false)
const path = officer.localId + '/sites/' + x
assert.equal((await cloud.read(officer.idToken, path)).building.id, x)
await assert.rejects(cloud.read(alice.idToken, path), { status: 403 })
const url =
  'http://127.0.0.1:8080/v1/projects/' +
  project +
  '/databases/(default)/documents/environments/synthetic/buildingUsers/' +
  path
assert.equal((await fetch(url)).status, 403)
assert.equal(
  (await fetch(url, { method: 'DELETE', headers: { Authorization: 'Bearer ' + officer.idToken } })).status,
  403,
)
await a.call('member', x, { login: 'officer', role: 'remove' })
await assert.rejects(cloud.read(officer.idToken, path), { status: 404 })
assert.deepEqual((await c.call('view')).inbox, [])
db.close()
console.log(
  'Cloud passed: three identities, two sites, four devices, routing, roles, denied reads/writes and revocation',
)
