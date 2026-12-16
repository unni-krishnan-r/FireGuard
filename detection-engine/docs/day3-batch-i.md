# FIREGUARD_DAY_3_BATCH_I_REPORT

16 December 2026 · D3-T12 · **Prototype verified. Production approval pending.**

## Decision

Keep one SQLite database. Commit the local room state, incident lineage and every original generated envelope together. Keep each envelope in pending exactly once. A separate owner transaction marks a bounded number eligible for sync. Transition events take precedence over periodic telemetry when space opens. No system replaces, evicts or regenerates accepted data. The numeric limits stay 10,000 by default and 75,000 for demos. Their proposed meaning changes from total stored rows to admitted rows including dead entries. This requires explicit approval.

[Existing and proposed transaction diagrams, ordering, storage and migration](storage-exhaustion-design.md) · [Failure matrix and compatibility evidence](local-detection-continuity.md)

**Production still stops on outbox exhaustion.** The protected behavior and all Batch H dependencies remain in place. Neither a new service nor a second database is required.

## What requires controller approval

1. In delivery.py, introduce a versioned, explicitly selected continuity store with a reviewed v1 backup, migration and rollback procedure. Add position, priority and deferred metadata plus indexes. Validate v2 on every reopen. Preserve existing id, body, checksum, attempts, due, dead status and room signature. Keep legacy mode for v1 and protect older readers from v2.
2. In Store.commit, remove the row-limit rollback **only for the approved new mode**. Atomically retain every newly generated envelope as deferred with the matching room state. Preserve duplicate checking and roll back on real persistence errors or inconsistent immutable content. Keep existing event generation, thresholds and advisory policy.
3. In Store.next_delivery, separately promote at most 64 eligible rows per poll within available capacity, using priority and stable order. Select admitted rows only. Guard completion against stale or unadmitted snapshots. Keep the exclusive owner, typed ACK validation, C01 terminal retention and existing background budget and rate control. Surface blocked heads and unresolved predecessor gaps. Benchmark indexed occupancy queries or maintain a verified owner count before enabling live use.
4. In runtime.py and background.py, distinguish local commit failure from post-commit sync failure. Pause sync and report promotion errors without claiming that the accepted input rolled back. A storage problem affecting local durability still stops capture. Test status after a failed poll while the runtime continues. No worker-side SQL or network changes needed.
5. In gateway.py, change row-headroom startup rejection to explicit deferral status in continuity mode only. Retain disk checks, mandatory capture requirements and three-room bounds. Update console, health and recording reports from actual admitted, deferred, dead and disk counts. Include overdue telemetry and reconciliation warnings. Require an explicit activation and migration choice before rollout.
6. Add production-path acceptance coverage for preflight, migration interruption, failed promotion during background processing, saturated capture, quota pause/resume, recording, crash recovery and timing on the target laptop. Preserve the existing stop-on-overflow tests for legacy mode. Keep the Firebase adapter, client rules, firmware and runtime defaults unchanged.

## Verification commands

Separate PowerShell sessions from the repository root. The prototype file is explicitly selected and is outside the protected suite.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

~~~powershell
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tools/check_continuity.py
~~~

| Verification | Passed | Failed | Wall time |
|---|---:|---:|---:|
| Protected local suite | 371 | 0 | 34.52 s |
| Protected Firebase emulator suite | 13 | 0 | 14.42 s with orchestration |
| Separate prototype cases | 16 | 0 | 142.37 s |

The 384 protected tests remain intact. Firebase phases passed 11 in 1.81 s, 1 in 0.91 s with both services stopped, and 1 in 1.47 s after import. All observed emulator listeners used 127.0.0.1. Both intentional shutdowns reported SIGINT and the configured ports were released. No final pytest warnings. The first short lifecycle fixture held CRITICAL because of stuck sensors. An independent regression now covers that case alongside a varying-input recovery scenario.

## Findings and remaining risk

| Three rooms, three logical hours, full admission from start | Mixed | Repeated loss |
|---|---:|---:|
| Admitted backlog at start | 75,000 | 10,000 |
| Readings committed | 16,200 | 16,200 |
| Newly deferred events, including 16,200 telemetry | 16,293 | 48,240 |
| Mock receipts verified against original ordered bytes | 91,293 | 58,240 |
| Rows left after mock recovery | 0 | 0 |

The mixed script opened nine incidents, escalated three and closed six. Three remained active after restart and drain. Separate tests proved that critical openings survived full and all-dead admission, and that conflicts and wrong ACKs retained sender evidence. All six Day 2 synthetic checkpoint copies migrated and reopened, with source hashes unchanged. Earlier queues were empty, so nonempty v1 tests used generated data.

The prototype uses finite synthetic streams, real local SQLite commits, forced exits of disposable child processes and a controlled SQLite allocation error. It is not wired to production Gateway preflight or production reporting. The full queue and the 75,000-row limit are still hard stops in the current engine. The proposed design increases total local storage needs. A full device still prevents durable incident persistence. Sustained priority traffic can defer telemetry indefinitely, and all-dead slots require explicit review. Current worker polling can propagate a storage error after a successful local commit. That distinction must be handled before rollout.

## Git and deliverables

Branch main, HEAD `be00629798043190222220ef0034cf659b8f257e`. This batch adds five untracked files under detection-engine.

- [docs/day3-batch-i.md](day3-batch-i.md) provides the approval decision and results.
- [docs/local-detection-continuity.md](local-detection-continuity.md) records alternatives, failure evidence, timing and storage measurements.
- [docs/storage-exhaustion-design.md](storage-exhaustion-design.md) documents transaction boundaries, recovery and migration.
- [tools/continuity_prototype.py](../tools/continuity_prototype.py) contains the disposable SQLite experiment.
- [tools/check_continuity.py](../tools/check_continuity.py) contains 16 separately selected cases.

The prior tracked diff remains 9 files, +11,442/-1,792. Earlier CRLF warnings remain. No production code, owner database, dependency version, firmware or Firebase configuration was changed. There was no hardware activity, external delivery, commit or push.

**Next decision** — approve or revise the six production changes above for an opt-in implementation. No production migration or rollout has started. Stopped for Main Project Controller review.
