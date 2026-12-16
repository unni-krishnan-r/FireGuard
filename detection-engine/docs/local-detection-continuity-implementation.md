# D3-T13 | Local detection continuity implementation

16 December 2026 · Production code with explicit opt-in. [Migration](sqlite-v2-migration.md) · [Acceptance evidence](production-continuity-verification.md)

## Use

For a new, synthetic, offline capture from detection-engine with unused paths

~~~powershell
.\.venv\Scripts\python.exe -B -m detection_engine record-demo --continuity --demo-preset --db generated\batch-j.sqlite --record generated\batch-j-session
~~~

This command uses the short built-in mock serial script. It does not simulate three hours. The production-path workload tests inject two longer scripts. Omit `--continuity` to retain v1 for an existing legacy workflow. Continuing v2 sessions require the same checkpoint settings, source identity and increasing elapsed origin. Independent replays use a fresh database and separate source.

Use `Config(database=path, continuity=True)` for the runtime API. No new transport is selected by the flag. The existing background delivery API is explicitly enabled by the caller using an approved immutable source binding and a reviewed budget. The physical Gateway remains disconnected from live Firebase. The v2 Gateway keeps synthetic events pending for inspection instead of invoking the legacy test receiver at shutdown. No fake confirmation is applied to a recovered v2 queue.

## Transactions

[Store](../src/detection_engine/delivery.py) owns the only SQLite writer. [ContinuityStore](../src/detection_engine/outbox_v2.py) changes staging, scheduling and status. [Runtime](../src/detection_engine/runtime.py) runs detection and the advisor as before.

~~~text
Observation -> rule decision -> original v1 envelopes
 L | BEGIN on first write
   |    replace room and sequence checkpoint
   |    stage new canonical envelopes in pending with deferred=1
   |    existing key requires identical body and checksum
   | COMMIT -> local decision durable
   |
 P | BEGIN IMMEDIATE when free slots and eligible work exist
   |    promote at most min(free, 64) by changing only deferred
   | COMMIT -> eligible head may be sent
   |
   | one request, no database transaction during SDK calls
   |
 C | owner checks immutable head snapshot, admission and ACK
   | BEGIN on first write
   |    on positive, update fairness counter and delete this row
   |    otherwise update retry or terminal status when applicable
   | COMMIT -> next promotion can reuse free space
~~~

With no worker, acquisition promotes after a successful local group. With a worker, the owner polls after inputs and promotion runs on eligible dispatch. Poll the worker during idle periods as in Batch H. Budget or service pauses can leave rows deferred even if slots are free. The synchronous owner also promotes before each selection. The queue retains canonical bytes and digest once per key. There is no bulk copy to worker memory. The durable room row captures current incident state. Accepted events are still removed after valid ACKs, so this does not create a permanent local archive.

### Priority and dependencies

1. Capacity counts admitted non-dead rows plus dead rows. The default is 10,000. The demo preset allows 75,000, selects every reading, and retains the three-room, 10,800-second plan. Existing entries are never evicted if the limit decreases.
2. Position is stable for a resident row. Incident, severity and health share one ordered priority. Telemetry is the other. Earlier same-priority retries prevent later rows from passing the head until due. A different priority can still make progress.
3. Every transition following a dead transition for the same stream and room is held for reconciliation. No closure is sent over a failed opening. No downstream predecessor repair is inferred. A dead telemetry item does not fence unrelated transitions. A full set of dead or otherwise blocked admitted items can still halt sync. Local persistence continues while storage works.
4. After seven positive transition receipts, the next eligible telemetry gets a turn. If none is admitted, promotion reserves the first available slot for waiting telemetry. The counter and ACK deletion commit together. It survives restart. There is no fixed latency promise under loss, exhausted quota, retry delays or blocked slots.
5. Only typed positive ACKs with matching key and unchanged admission snapshot delete. Wrong-key, stale and deferred-row completions cannot confirm an event. Exact retries rely on the receiver's existing immutable receipt. C01 preserves the first document and marks conflicting sender data dead. No automatic dead-event purge or rekeying.

## Operational reporting

[Gateway preflight](../src/detection_engine/gateway.py) warns on insufficient admission headroom in v2. Unknown or insufficient disk margin still stops startup. The existing free-space estimate allows 4 KiB per planned envelope, 8 KiB per recorded input if enabled and 16 MiB per destination volume. The three-hour three-room baseline plans up to 64,800 sample envelopes. Additional ticks, WAL, database indexes and other disk users can exceed estimates. Without a specified duration the full run cannot be forecast.

| Report field | Meaning |
|---|---|
| pending, dead, deferred | Disjoint admitted non-dead, retained terminal and waiting rows. |
| outstanding | Sum of all three. Deferred telemetry and transitions are reported separately. |
| oldest_outstanding_age_s | Nonnegative host-clock age of the earliest outstanding row. Null when empty. Legacy ages start on migration. Clock adjustments can skew it. |
| sync_degraded, sync_paused, sync_error | Saturation, waiting work, reconciliation, worker pauses or a synchronization fault. |
| reconciliation_required | Dead evidence needs review, even when other work continues. |
| available_disk_bytes, estimated_storage_bytes, disk_margin_bytes | Available database-volume space, estimated remaining incremental bytes and minimum per-volume margin after reserves. Estimates update periodically and are not reservations. |
| persistence_failed, reason, counters | Failed local commits stop acquisition. SQLite full has a separate counter. |

The exclusive owner keeps lightweight counts updated after commits and reconstructs them from validated rows on restart. Preflight and status account for real acknowledgements as well as new inputs. Existing output and the shutdown log identify failed local commitments. If recording is enabled, only a completed sealed recording is replayable. An observation can precede a failed commit.

## Failure handling

A local write failure rolls back the checkpoint group and stops the runtime. No durable operation is promised if SQLite cannot write. Keep WAL and data files together. Restore disk headroom, verify the last committed sequence and replay known uncommitted input only after review.

In contrast, an admission or ACK storage fault after L pauses dispatch, rolls back any active synchronization operation and recounts resident states. A verified reopen clears the store-level pause. The owner can continue to persist later observations while storage remains usable. If rollback or recount itself fails, stop and inspect the checkpoint. The integration tests exercise a failed promotion and a failed ACK delete. The background thread still handles at most one immutable payload and a bounded shutdown can leave a late unconfirmed write for idempotent reconciliation.

Review conflicting sender and receiver bytes and predecessor history before resolving a dead row. No automatic resolution tool was added. Do not edit SQLite by hand or treat a retry budget as the project's actual Firebase quota.
