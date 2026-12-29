// Device-independent, data-only push. A notification is a prompt to re-fetch
// an authorized view. No addresses, measurements or human names go in the payload.
export function pushMessage(job) {
  const { incident, building, transition, idempotencyKey } = job
  if (!['open', 'resolved'].includes(transition) || !incident || !building || !idempotencyKey)
    throw Error('Incomplete push job')
  return { data: { type: 'fireguard.drill', building, incident, transition } }
}

// The local sink confirms acceptance, never delivery to a handset. A crash after
// acceptance but before the outbox update is safe to retry with the same key.
export function testPush(db, now) {
  db.exec(`CREATE TABLE IF NOT EXISTS test_push (
    key TEXT PRIMARY KEY, login TEXT NOT NULL, building TEXT NOT NULL,
    payload TEXT NOT NULL, accepted INTEGER NOT NULL,
    FOREIGN KEY(building,login) REFERENCES members(building,login) ON DELETE CASCADE
  ) STRICT`)
  const insert = db.prepare('INSERT INTO test_push VALUES(?,?,?,?,?) ON CONFLICT(key) DO NOTHING')
  const check = db.prepare('SELECT login,building,payload FROM test_push WHERE key=?')
  return async (job) => {
    const payload = JSON.stringify(pushMessage(job))
    insert.run(job.idempotencyKey, job.login, job.building, payload, now())
    const row = check.get(job.idempotencyKey)
    if (row?.login !== job.login || row.building !== job.building || row.payload !== payload)
      throw Error('Push routing conflict')
  }
}
