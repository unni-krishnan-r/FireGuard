# Batch M | Firestore write reservations

## What is protected

The control is a **local attempt limit**. It cannot read the provider's remaining quota or detect another laptop, console edits or an unrelated application. One authoritative [SQLite ledger](../src/detection_engine/quota.py) is required per project on the trusted laptop. It spans all demo and acquisition IDs. Placing it inside a presentation checkpoint would reset the limit on every new presentation. Keep it separate from every acquisition database, on local durable storage in an ignored private directory. Do not use synchronized folders or a separate copy for each operator.

Initialization is explicit. After owner approval and reconciliation of any same-day usage, create the file **once** using `WriteBudget.initialize(path, project)`. Prefer a verified unused quota day. If existing usage is uncertain, do not commission that day. Defaults are 18,000 attempts and a final 100 reserved within that cap for transitions and session markers. The latter is a local design choice. The initialization API accepts a cap from 1 to 20,000 and a reserve smaller than that cap. Smaller caps default to at most 10% reserved. Raising the cap erodes headroom. A second initialization refuses an existing path.

Open subsequent sessions with `WriteBudget(path, project)`. Missing file, project mismatch or unusable storage must stop dispatch. Do not initialize a new file to recover a lost one. Reconcile against a trusted backup, review other writers and wait for a verified new quota day if necessary. Preserve the original ledger. The implementation cannot detect an operator deliberately selecting a different fresh path or rolling back the entire disk.

## Accounting

The [background worker](../src/detection_engine/background.py) retains its attempt and rate ceilings. Those are per worker and can stop it earlier. Resuming or replacing the worker cannot replenish the shared allowance. Every operational SDK writer receives the same ledger from the commission. The event adapter records `telemetry`, `incident`, `severity` and `health`. The other categories are `marker`, `status` and `other`. Every additional application-controlled write must call `charge("other")` first. The browser is read-only. Operator claims live in Auth, outside Firestore. The emulator fixture also charges the test operator grant.

1. The SDK thread validates the destination and envelope. It reserves a unit with `BEGIN IMMEDIATE` and `synchronous=FULL`. A short-lived connection serializes charges between threads and sessions. Counts are grouped by Pacific date and category. No network request runs inside the transaction.
2. Only after commit can the corresponding create or set RPC proceed. There is no refund on process exit, timeout, rejection, duplicate or ambiguous result. Each retry needs another reservation. An identical receipt after a lost acknowledgement can thus use two local units. The write RPCs disable SDK retries. This is not a measurement of physical writes or every transport operation.
3. At the transition reserve, periodic status and other ordinary writes stop. When telemetry reaches the gate, v2 dispatch restricts itself to eligible incident, severity and health transitions. They retain order and the earlier-dead-transition fence. If all slots are occupied, an eligible deferred transition may exchange admission with a never-attempted telemetry row in one transaction. The sample remains durable with its original position, body, key and checksum. Neither attempted rows nor dead rows are displaced. If no slot can be freed safely, delivery waits.
4. At full exhaustion, clock hold or ledger error the worker pauses without applying an ACK or consuming an outbox retry. The existing application-level attempt ceiling still applies. Acquisition and SQLite commits continue while disk and the local checkpoint are healthy. The status worker skips failed publications and the viewer masks the old report after 35 seconds.

## Day boundary and recovery

[Firestore resets around midnight Pacific time](https://firebase.google.com/docs/firestore/quotas). The ledger uses `America/Los_Angeles` and the installed timezone database, including daylight-saving changes. A two-minute hold on either side of midnight reduces uncertainty. This margin is not a guarantee of provider reset. No midnight timer deletes history. Each new date selects its own counts.

The worker treats a wall clock earlier than its last charge, an invalid time or more than five seconds of wall/monotonic divergence as a hold. On opening after more than 26 hours since the last charge, verify the system clock and provider date independently, then reopen with `reviewed_day="YYYY-MM-DD"` for the verified Pacific date. This acknowledges a long gap and does not erase usage. A local clock cannot authenticate time or reliably detect all clock changes while powered down.

Inspect `budget.usage()`, `runtime.health()` and the clock. Distinguish `priority_reserve`, `daily_budget`, `budget_clock`, `budget_boundary` and `budget_storage` from a Firestore quota response. After review, use `worker.resume()` to leave priority-only mode or a pause. Restart a depleted per-worker allowance under the **same** binding and ledger. A divergent clock baseline requires a verified reopen. Never re-key or discard rows. If Firebase reports quota exhaustion, investigate provider usage even if local units remain.

## Planning and evidence

The [documented free allowance](https://firebase.google.com/docs/firestore/quotas) is 20,000 writes and 50,000 reads daily. The 18,000 cap leaves a nominal 2,000-write margin before unrelated usage. In a three-hour half-open interval at two-second synchronization, a single 15-second heartbeat covers all rooms.

| Rooms | Samples | Status | One marker | Total before transitions | Remaining local units |
|---|---:|---:|---:|---:|---:|
| 1 | 5,400 | 720 | 1 | 6,121 | 11,879 |
| 2 | 10,800 | 720 | 1 | 11,521 | 6,479 |
| 3 | 16,200 | 720 | 1 | 16,921 | 1,079 |

Subtract retries, other activity, additional starts and any endpoint samples. At three rooms only 979 ordinary units remain before the internal priority reserve. The previous high-churn workload can exceed the entire allowance. Retain excess locally.

Read pressure is separate. The [dashboard](dashboard-scalability.md) has up to 243 live event slots plus two direct documents. A three-room full initial attachment can therefore return 245 documents. Each manual history page returns at most 60. One viewer following all nominal samples and statuses can see around 16,920 updates before transitions, marker, initial reads, window changes or reconnects. Three such viewers already imply 50,760 updates. Use one viewer. Add marker lookups from each SDK adapter opening, duplicate lookups, empty-query minimums and [listener reconnect costs](https://firebase.google.com/docs/firestore/pricing). The operational claims policy needs no grant-document read. Monitor actual usage separately.

The metered emulator demonstration charged 180 telemetry, 3 incident, 11 severity, 8 health, 3 status, 1 marker and 1 other, totalling 207. The isolated large-query fixture directly seeds 21,361 additional emulator records. It is intentionally excluded from live dispatch and the budget proof. Never run that fixture against a real project.
