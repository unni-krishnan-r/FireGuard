import { testPush } from './push.mjs'

// Transactional dry-run outbox. There is deliberately no network delivery provider.
export function deliveryWorker(db, now, simulate = testPush(db, now)) {
  const queue = db.prepare(`INSERT OR IGNORE INTO deliveries(building,login,incident,transition,due)
    SELECT building,login,incident,?,? FROM inbox WHERE incident=?`)
  const due = db.prepare(
    `SELECT rowid AS id FROM deliveries WHERE simulatedAt IS NULL AND attempts<6 AND due<=? ORDER BY due LIMIT 50`,
  )
  const recipient = db.prepare(`SELECT d.incident,d.transition,d.building,d.login,d.attempts FROM deliveries d
    JOIN members m ON d.building=m.building AND d.login=m.login
    JOIN incidents i ON i.id=d.incident
    WHERE d.rowid=? AND d.attempts<6 AND d.simulatedAt IS NULL AND (d.transition='resolved' OR i.resolved IS NULL)`)
  const complete = db.prepare(
    'UPDATE deliveries SET simulatedAt=? WHERE rowid=? AND incident=? AND login=? AND transition=?',
  )
  const retry = db.prepare(
    'UPDATE deliveries SET attempts=attempts+1,due=? WHERE rowid=? AND incident=? AND login=? AND transition=?',
  )
  const cancel = db.prepare(
    "DELETE FROM deliveries WHERE incident=? AND transition='open' AND simulatedAt IS NULL",
  )
  let running = false
  return {
    queue(incident, transition) {
      if (transition === 'resolved') cancel.run(incident)
      queue.run(transition, now(), incident)
    },
    async drain() {
      if (running) return
      running = true
      try {
        for (const { id } of due.all(now())) {
          const row = recipient.get(id)
          if (!row) continue
          const key = [id, row.incident, row.login, row.transition]
          try {
            await simulate({ ...row, idempotencyKey: key.slice(1).join('/') })
            complete.run(now(), ...key)
          } catch (error) {
            if (error?.permanent === true) {
              db.prepare(
                'UPDATE deliveries SET attempts=6 WHERE rowid=? AND incident=? AND login=? AND transition=?',
              ).run(...key)
              continue
            }
            retry.run(now() + Math.min(60000, 1000 * 2 ** row.attempts), ...key)
          }
        }
      } finally {
        running = false
      }
    },
  }
}
