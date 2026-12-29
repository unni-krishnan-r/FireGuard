import test from 'node:test'
import assert from 'node:assert/strict'
import { DatabaseSync } from 'node:sqlite'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { registry } from './registry.mjs'
import { deliveryWorker } from './notifications.mjs'
import { signup, site, gateway, node } from './fixtures.mjs'

test('gateway routing, persisted ordering, notification retry, cancellation and revocation', async (t) => {
  const path = join(mkdtempSync(join(tmpdir(), 'fg-ingest-')), 'disposable.sqlite')
  let at = 10000
  const now = () => at
  let store = registry(path, now)
  const sql = new DatabaseSync(path)
  t.after(() => {
    sql.close()
    store.close()
  })
  const { call } = await signup(store, 'owner')
  await signup(store, 'resident')
  const x = await site(call, 'North'),
    y = await site(call, 'South')
  const gx = await gateway(call, x.building),
    gy = await gateway(call, y.building)
  const nx = await node(call, x, gx)
  await call('member', x.building, { login: 'resident', role: 'occupant' })
  const secret = (id) => sql.prepare('SELECT secret FROM fixtures WHERE id=?').get(id).secret
  const auth = { gatewayId: gx, gatewaySecret: secret(gx), nodeId: nx, nodeSecret: secret(nx) }
  store.tick()
  at += 100
  const sample = { at, temp: 49, humidity: 45, mq2: 405, flame: false }
  for (const change of [
    { gatewaySecret: 'wrong' },
    { nodeSecret: 'wrong' },
    { gatewayId: gy, gatewaySecret: secret(gy) },
  ])
    assert.equal(store.ingest({ ...auth, ...change }, sample), false)
  for (const change of [
    { at: at - 6000 },
    { at: at + 1 },
    { temp: NaN },
    { humidity: 110 },
    { roomId: y.roomId },
    { mq2: 3.5 },
  ])
    assert.equal(store.ingest(auth, { ...sample, ...change }), false)
  assert.equal(store.ingest(auth, sample), true)
  assert.equal(store.ingest(auth, sample), false)
  assert.equal((await call('view', x.building)).incidents.length, 1)
  assert.equal((await call('view', y.building)).incidents.length, 0)
  const messages = []
  const worker = deliveryWorker(sql, now, async (m) => {
    messages.push(m)
    if (!m.attempts) throw Error('synthetic outage')
  })
  await worker.drain()
  await worker.drain()
  assert.equal(messages.length, 2)
  await call('member', x.building, { login: 'resident', role: 'remove' })
  at += 1000
  await Promise.all([worker.drain(), worker.drain()])
  assert.equal(messages.length, 3)
  assert.equal(messages[2].login, 'owner')
  assert.equal(messages[2].idempotencyKey, messages.find((m) => m.login === 'owner').idempotencyKey)
  store.tick()
  assert.equal((await call('view', x.building)).incidents[0].resolved, at)
  const last = at
  store.close()
  store = registry(path, now)
  at -= 10
  store.tick()
  assert.equal(store.ingest(auth, { ...sample, at }), false)
  at = last + 1
  await store.deliver()
  assert.equal(sql.prepare('SELECT COUNT(*) AS n FROM deliveries WHERE simulatedAt IS NOT NULL').get().n, 2)
  store.tick()
  assert.equal(store.ingest(auth, { ...sample, at: ++at }), true)
  at++
  store.tick()
  assert.equal(
    sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE simulatedAt IS NULL AND transition='open'").get().n,
    0,
  )
})
