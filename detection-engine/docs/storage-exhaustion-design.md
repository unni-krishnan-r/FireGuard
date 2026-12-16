# D3-T12 | Proposed SQLite transaction boundaries

16 December 2026 · **Design for approval only.** Production remains at store version 1. This design applies only to an explicitly enabled future continuity mode. The prototype uses disposable synthetic databases.

## What currently stops detection

[Gateway](../src/detection_engine/gateway.py) preflights disk space and requires at least max(4, planned events) free rows, counting dead rows. It estimates usage from initial occupancy plus generated envelopes. [Runtime](../src/detection_engine/runtime.py) advances room state and derives the rule decision and advisory in RAM before [Store.commit](../src/detection_engine/delivery.py). A reading may emit telemetry plus incident, severity and health. A silent tick can also cause a transition.

~~~text
Current capture
  recorder.receive (optional) -> monitor + advisor -> candidate room and events
  BEGIN A
    replace room checkpoint
    insert immutable event group into pending, compare existing keys
    count all pending rows, including dead
      over limit -> ROLLBACK A -> runtime fails -> capture stops
      otherwise  -> COMMIT A -> recorder.processed and console
  select oldest non-dead head when due -> SDK outside transaction
  BEGIN B -> validate completion, delete exact positive or update retry/dead -> COMMIT B
~~~

A critical state visible only in memory after rollback is **uncommitted**. A worker completion polled after processing cannot save that failed transaction. Gateway can also refuse an otherwise recoverable restart before any input. Existing behavior stays covered by the protected suite.

## Recommendation

Keep one exclusive SQLite owner, one WAL database, synchronous FULL and one copy of each immutable envelope. Limit **admission to delivery**, not how many original events may be retained on disk. Preserve the 10,000 general default and 75,000 demonstration selection. This changes what the limit governs and therefore requires explicit approval. Retained storage is bounded by available disk, with separate preflight and warnings. Do not advertise a fixed total file bound.

~~~text
Proposed, only after approval
  observation -> local rule decision and materialized envelopes
  BEGIN L (local)
    insert each new id/body/checksum once as deferred, in original generation order
    on repeated key require identical bytes and digest, preserve existing state
    replace room checkpoint including sequence history and active incident
  COMMIT L  --------------------------------------> local success
  [no capacity or network prerequisite for L]

  owner poll, only when allowed
  BEGIN P (promotion, independent of L)
    free = max(0, configured slots - admitted including dead)
    mark up to min(free, 64) oldest deferred transitions then telemetry as admitted
  COMMIT P -> select one admitted, non-dead, due head
               -> worker sends canonical bytes, no SQLite access
  BEGIN C (completion, existing ACK policy)
    validate same snapshot and exact typed ACK key
    accepted -> delete only that admitted row
    retryable -> retain due/attempts, or pause on service failure
    terminal -> retain dead for reconciliation
  COMMIT C -> next poll can reuse freed space
~~~

L remains atomic for room state and every generated event. This avoids a crash gap between updating the incident and recording its original export evidence. The existing room row is a latest-state checkpoint. Original incident, health and severity envelopes document the transitions until confirmed delivery. There is no permanent local audit archive of already acknowledged events. Requiring a perpetual archive would change retention and storage scope.

### Ordering and idempotency

- Persist a positive local position for each resident row. Assign from the largest resident position plus one under the exclusive owner. Reuse after deletion is harmless because this is queue order only. Never derive a new event key from it. [SQLite can change implicit rowids during VACUUM](https://www.sqlite.org/rowidtable.html), so use rowid only to initialize v1 order.
- Use two priorities. Incident, severity and health share priority zero, preserving their relative production order, including open, escalation and closure. Telemetry is priority one. Apply the same order at promotion and dispatch. No eviction or cancellation of in-flight telemetry. A full admitted set needs at least one confirmed removal before deferred events can enter. Delivery order across classes can differ from sample time. Retain original clocks and sequence.
- A future-due head blocks later rows of its class. A deferred head with zero free slots cannot displace an admitted item. Dead rows still consume slots. A dead predecessor can leave a remote lifecycle gap under the existing policy. Report unresolved lineage and reconcile before claiming a complete incident history. Severe sustained transition traffic can starve telemetry. Report its count and oldest age, then drain after capture.
- The original primary key spans both states. Promotion only changes metadata. No copying or regenerating historical bodies. A same-key mismatch within L rolls back the complete group and requires investigation. A remote conflict leaves the receiver original intact and retains the sender row as dead. After a successful local deletion there is no local tombstone. A repeated submission relies on the existing immutable remote receipt for idempotency.

### Failure boundaries

| Failure point | Durable outcome and response |
|---|---|
| Before L commits | Retain the last complete checkpoint. Stop and identify the uncommitted input. Never continue from speculative RAM. |
| After L, before P | Room and all generated envelopes survive together. Resume promotion from SQLite. |
| Inside P | Roll back promotion. L remains intact. Recount before retry. Pause delivery on admission failure and check storage health. |
| After P, before SDK or while offline | Admitted row survives. No positive ACK exists. Resume under the same binding and a reviewed attempt budget. |
| Remote commit, lost reply or failed C | Reconcile by the same key and bytes. Wrong or stale completion cannot delete. An uncertain local commit requires reopen and inspection. |
| Shutdown or process interruption | Stop scheduling, bound the worker join, retain unconfirmed rows and restore from SQLite. Keep the database and WAL together. |
| SQLite full, I/O error, damaged checkpoint | A row limit is distinct from device storage. [SQLite may roll back a statement or transaction](https://www.sqlite.org/lang_transaction.html). Roll back any active transaction, flag persistence failure and stop if a durable local commit cannot be guaranteed. Preserve evidence, restore space and explicitly reconcile. Do not promise durable detection on a full device. |

### Compatibility and migration

Use an explicit, offline, reviewed v1-to-v2 migration with acquisition and the worker stopped. Back up via a consistent SQLite snapshot, verify restoration and free space first. Under exclusive ownership validate v1 integrity, signature, stored rooms, canonical rows, checksums, identity and retry state. In one transaction add position, priority and deferred metadata to pending, initialize existing rows in their original rowid order as admitted including dead, create unique order and selection indexes and set user_version to 2 last. Unknown versions fail closed. Never change the v1 envelope schema or room signature. Old readers must refuse v2.

On restart verify metadata, matching priority, retry state, no deferred dead rows, unique positions and all existing validation. Do not silently evict rows if a lower configured limit is selected. Stop promotion until existing occupancy falls below it. No automatic downgrade. Restore an older backup only before new inputs, or reconcile every subsequent committed row first. The prototype migrates disposable v1 fixtures only. Production requires an explicit rollout and recovery gate.

### Storage and reporting

Keep the existing three-room limit and disk checks. At two-second input over 10,800 seconds, 16,200 readings can generate 64,800 sample envelopes before extra silent transitions. The existing 4 KiB/event estimate is 253.125 MiB, plus 16 MiB margin per destination volume and optional recording at 8 KiB/input (126.5625 MiB). Include additional migration/WAL/index headroom, existing allocation, extra health ticks and unrelated volume use. Estimates do not reserve space. Validate actual media separately.

In the new mode only, replace the row-headroom startup rejection with an observable deferred-delivery warning when disk checks pass. Keep insufficient or unknown disk headroom as a startup stop. Query actual admitted, dead, deferred by class and total outstanding, including restored rows. Report oldest deferred age, disk margin, admission saturation, paused/budget state and incomplete recording at startup, on changes and shutdown. Acknowledgements and promotions invalidate the existing initial-count-plus-generated estimate. Count pending versus deferred separately to avoid double counting.

No threshold, ML, firmware, Firestore rule, credential or external-service change is required.
