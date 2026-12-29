import test from 'node:test'
import assert from 'node:assert/strict'
import { DatabaseSync } from 'node:sqlite'
import { mkdtempSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { registry } from './registry.mjs'
import { deliveryWorker } from './notifications.mjs'
import { testPush } from './push.mjs'
import { signup, site, gateway, node } from './fixtures.mjs'

test('push is scoped, idempotent after a lost receipt, and bounded on transport failure', async (t) => {
  let clock = 10000
  const now = () => clock
  const file = join(mkdtempSync(join(tmpdir(), 'fg-push-')), 'test.sqlite')
  const store = registry(file, now),
    db = new DatabaseSync(file)
  t.after(() => {
    db.close()
    store.close()
  })
  const { call } = await signup(store, 'owner')
  const { call: officer } = await signup(store, 'officer')
  const { call: resident } = await signup(store, 'resident')
  const a = await site(call, 'North'),
    b = await site(call, 'South')
  await call('member', a.building, { login: 'officer', role: 'officer' })
  await call('member', b.building, { login: 'resident', role: 'occupant' })
  for (const site of [a, b]) {
    const deviceId = await node(call, site, await gateway(call, site.building))
    await call('heat', site.building, { deviceId, value: true })
  }
  store.tick()
  const deliver = testPush(db, now),
    counts = { owner: 0, resident: 0, officer: 0 }
  const worker = deliveryWorker(db, now, async (job) => {
    counts[job.login]++
    if (job.login === 'resident') throw Object.assign(Error('invalid endpoint'), { permanent: true })
    if (job.login === 'officer') throw Error('offline')
    await deliver(job)
    if (job.attempts === 0) throw Error('lost confirmation')
  })
  for (let n = 0; n < 9; n++) {
    await worker.drain()
    clock += 60000
  }
  assert.deepEqual(counts, { owner: 4, officer: 6, resident: 1 })
  assert.equal((await resident('view')).inbox[0].failed, 1)
  assert.equal((await officer('view')).inbox[0].failed, 1)
  const rows = db.prepare('SELECT * FROM test_push').all()
  assert.equal(rows.length, 2)
  assert.deepEqual(new Set(rows.map((row) => row.building)), new Set([a.building, b.building]))
  for (const row of rows) {
    assert.equal(row.login, 'owner')
    const payload = JSON.parse(row.payload)
    assert.deepEqual(Object.keys(payload.data).sort(), ['building', 'incident', 'transition', 'type'])
    assert.equal(payload.data.building, row.building)
    assert.equal(payload.data.transition, 'open')
  }
})
