import test from 'node:test'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { server } from './server.mjs'
import { registry } from './registry.mjs'

test('loopback API rejects foreign origins, missing credentials and source files', async (t) => {
  const app = server(registry(), new Map()).listen(0, '127.0.0.1')
  t.after(() => app.close())
  await once(app, 'listening')
  const origin = 'http://127.0.0.1:' + app.address().port
  const request = (from, body) =>
    fetch(origin + '/api', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: from },
      body,
    })
  assert.equal((await request('https://example.invalid', '{}')).status, 403)
  assert.equal((await request(origin, '{"action":"view"}')).status, 401)
  assert.equal((await request(origin, '[]')).status, 400)
  assert.equal((await request(origin, 'x'.repeat(4097))).status, 413)
  assert.equal((await fetch(origin + '/simulation/schema.sql')).status, 403)
})
