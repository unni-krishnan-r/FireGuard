# Operating and recovering the local runtime

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

This guide covers the local Member 1 simulator and replay engine. It does
not define a central database, live alarm service or approved transport.
Use dedicated, access-controlled local directories. Give sources stable,
opaque names (1-256 characters). Checkpoints contain plaintext identifiers,
measurement data and incident metadata. Never put secrets in source names.

## Start, observe and stop

Use one Runtime as a context manager on one thread. The caller owns the
producer, the order of inputs and the decision to call Store.deliver. There
are no background workers. Use one owner per database. SQLite uses exclusive
locking for the whole session, WAL, synchronous FULL and a 500 ms busy
timeout. A second owner or competing inspector can get a lock error.
Do not put this file on a shared filesystem. The health command needs a
stopped owner and writable access for SQLite recovery and index setup.

```powershell
$p = '.venv\Scripts\python.exe'
& $p -m detection_engine health --db generated/d02c/verified/demo/state.sqlite --optical falling
```

Inspect the effective model mode and policy separately. Default runtime mode
is rule. The hybrid default gate is original. The persistent and corroborated
gates are opt-in. The plain health command is a cold preview. It shows the
last committed health separately. Neither a prior HEALTHY value nor a cold
STARTUP state establishes environmental safety.

Manual submit returns false when the queue is full. Keep that input and
retry after flushing. Bulk consume handles this automatically. Serial mocks
flush immediately. Normal context exit and KeyboardInterrupt between records
drain accepted work. A producer exception drains the accepted prefix and
propagates. A processing interruption or storage failure stops that instance
without advancing later queued entries. An unrelated exception in the body
of a context can also leave manually submitted work undrained. The queue is
volatile. Inspect shutdown undrained and retain a replayable upstream source.

## Durable boundary and restart

One transaction replaces the affected room checkpoint and enqueues every
envelope from a published snapshot. A silent tick that publishes nothing does
not write. Checkpoint fields include source and room identity, clock bounds,
sequence history, active incident ID, peak severity and health. The database
stores the latest checkpoint and unacknowledged or dead rows, not a permanent
history of every observation or acknowledged transition.

After a stop, reopen using identical rule settings, source name, provenance,
room IDs, sequence order and elapsed-time origin. Reuse the intended model pin
and review policy. The checkpoint signature covers Settings, not the adapter,
model, review policy or delivery budget. Restore retains active IDs, warning
and critical severity and stale/offline status. Other health restarts at
STARTUP. Nonactive severity becomes UNKNOWN. Baseline, windows, ML streaks
and recovery votes start empty. Four new qualifying observations are required
by the default recovery rule. Gaps interrupt progress. Unavailable values
and silence cannot qualify a recovery. Replay from the last committed position
with the same clocks. CSV replay uses estimated times and cannot reconstruct
a real outage. The system cannot infer actual elapsed downtime or a device
boot identity.

## Troubleshooting

| Signal | Interpretation and action |
| --- | --- |
| checkpoint_startup_failed or locked | Check the current owner, directory access, rule settings and schema. Wait for the owner to close. Never try a second writer to bypass contention. |
| Incompatible state, failed integrity check, malformed body | Stop processing. Preserve the database and its matching WAL/SHM files together while stopped. Investigate on an isolated copy. Reconcile active incidents and undelivered keys before any operator-approved restore. Never silently delete, recreate or edit the original. |
| source_disconnected or source_retries_exhausted | Transport failed or the finite attempts ended. Check source_state, expected rooms and elapsed time. A caller must supervise resumption and keep advancing room time during silence. No unattended reconnect worker runs after exhaustion. |
| telemetry_quality, ignored_temporal, health_DEGRADED | Inspect malformed/invalid counts, gaps, timing, sensor quality and profile. An invalid measurement may still have a critical valid sibling. A discarded record is not a clean observation. |
| model_fallback | Rules continue. Check the trusted hash and falling profile, then restart with a verified artifact. Never derive trust from a sidecar next to an unknown model. |
| queue_full | A bounded flush or producer pause was required. Check queue_peak and backpressure. These are not measured transport losses. |
| room_capacity | No active context is evicted. Check unexpected identities. Do not change capacity against an existing signed settings profile without a reviewed migration. |
| persistence_error, outbox_storage_failure, failed status | Stop and close the owner. Inspect free space, permissions and I/O errors. Treat in-memory state and counters as provisional. Reopen and verify the committed checkpoint before replay. A failed ACK write may cause redelivery. |
| outbox_capacity | Admission rolled back with the checkpoint. Drain live rows or reconcile dead rows under supervision, then replay the failed sample. No automated dead-letter purge exists. |
| delivery_deferred or delivery_dead | Inspect pending, dead and per-session delivery counters. Check receiver deduplication and reconcile keys, including earlier missing opens, before replay. There is no automatic dead-row retry. |

Source state describes the latest transport activity seen by the instance.
Use per-room health and monitor state for individual rooms. Counters reset on
restart. The pending and dead counts come from SQLite. The runtime does not
log raw frames, adapter messages or database paths in its structured errors.

## Mock delivery semantics

Call deliver in bounded batches. It works in insertion order among live rows.
A deferred head blocks later live messages. An initial send plus three retries
is the default. Calls must be scheduled again at or after the due time.
Delays are 1, 2 and 4 seconds. Use consistent epoch seconds across real
restarts. Only deterministic tests inject virtual time. Positive acceptance
requires the exact key and boolean ACK fields. Negative terminal responses
and exhausted retries leave visible dead rows counted against capacity.
Dead rows do not block later live delivery.

A synchronous adapter can block the caller. The adapter must enforce any
future transport timeout. An ACK and the local deletion cannot be committed
atomically across systems. Deduplicate transactionally on the receiver by
idempotency key and reconcile uncertain outcomes. A key identifies a logical
event, not an authenticated sender. The mock only remembers keys in memory.
See [Member 2 proposal](member-2.md) and [execution evidence](day2-batch-c.md).
