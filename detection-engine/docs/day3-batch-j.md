# FIREGUARD_DAY_3_BATCH_J_REPORT

16 December 2026 · D3-T13 · **Production implementation complete, opt-in rollout pending controller review.**

## Executive result

SQLite v2 continued local detection with no free delivery slots. Both simulated three-room, three-hour Gateway runs persisted all 16,200 readings each. Across both runs 149,704 event receipts, including pre-existing synthetic backlogs, were verified by the local test receiver. Both reopened with zero outstanding entries and the expected incident state. All **400 protected cases** and **23 new production cases** passed.

No owner checkpoint was upgraded in place. Select `--continuity` on a new Gateway database or explicitly migrate an existing v1 database first. Existing v1 operation retains the earlier hard capacity stop. No live Firebase routing was enabled.

## Implementation

[Operating guide and transaction diagram](local-detection-continuity-implementation.md) · [Verified migration and recovery procedure](sqlite-v2-migration.md) · [Exact commands and detailed test results](production-continuity-verification.md)

- Commit the room/incident checkpoint and original event bytes together before considering available synchronization slots. Deferred rows occupy disk in the same database. Preserve the 10,000 general and 75,000 demo limits for admitted rows, including dead entries.
- Promote up to 64 per transaction. Give transitions priority while preserving their order. Hold later transitions for a room whose predecessor is dead. Reserve a telemetry turn after seven confirmed transitions when eligible. Persist that counter atomically with the ACK.
- Keep one owner and a bounded single-flight worker. Honor existing local attempt budgets, scope validation, deadlines, idempotency and C01. Pause synchronization if admission or ACK storage fails after a successful local commit. Fail closed when the actual local checkpoint cannot be persisted.
- Report admitted, deferred and dead counts, class breakdown, oldest age, reconciliation and degradation, available bytes, estimated storage and disk margin. Migration time supplies the earliest known wall time for legacy events.
- Verify an exclusive SQLite snapshot by integrity check and logical SHA-256 before migration. Restore to a fresh destination only. Tests covered interrupted migration and restart, nonempty histories, retries, terminal evidence and refusal of unknown versions. All six historical Day 2 copies passed the CLI procedure. The originals stayed unchanged.

## Verification summary

| Suite | Passed | Failed |
|---|---:|---:|
| Protected local | 371 | 0 |
| Protected Firebase | 13 | 0 |
| Protected isolated prototype | 16 | 0 |
| New runtime, migration and Gateway | 21 | 0 |
| New v2 Firebase | 2 | 0 |
| Total | **423** | **0** |

The default suite passed 392/392 in 174.31 s. The separate prototype passed in 146.84 s. The 15 emulator checks and lifecycle overhead took 16.69 s. Emulator access stayed on 127.0.0.1. No production credentials or network security changes were needed. Test development corrections are recorded in the verification report. No protected test was removed or weakened.

| Production Gateway workload | Mixed | Repeated sensor loss |
|---|---:|---:|
| Initially admitted | 75,000 | 10,000 |
| Newly deferred | 16,284 | 48,420 |
| Original / migrated / after-capture DB bytes | 68,587,520 / 95,260,672 / 115,085,312 | 9,142,272 / 12,677,120 / 76,832,768 |
| Capture processing time | 13.477 s | 15.604 s |
| Local mock receipts | 91,284 | 58,420 |
| Active incidents after recovery | 3 | 0 |

## Files and Git

All paths below are relative to detection-engine. Batch J changed or introduced the following files.

| Files | Reason |
|---|---|
| src/detection_engine/delivery.py, runtime.py, gateway.py | Transaction hooks, activation, admission, capture and monitoring |
| src/detection_engine/background.py | Separate post-commit synchronization faults from detection failures |
| src/detection_engine/outbox_v2.py, checkpoint.py | Versioned persistence, scheduling, backup, migration and restore |
| tests/test_outbox_v2.py, test_continuity_gateway.py | 21 production cases including forced failures and long workloads |
| tests/firebase_v2_checks.py, tools/check_firebase.py | Additional bounded emulator phase |
| docs/day3-batch-j.md, sqlite-v2-migration.md, local-detection-continuity-implementation.md, production-continuity-verification.md | Report and operator evidence |

Branch main at `be00629798043190222220ef0034cf659b8f257e`. The accumulated tracked diff against HEAD is 9 files, +11,533/-1,811 including earlier batches. This excludes the previously untracked background worker and emulator runner plus new files. No staged changes, commits or pushes. Existing Windows line-ending warnings remain. No dependency, detection, ML, firmware, serial grammar or Firebase Rules change.

## Remaining limitations and recommendation

A full physical disk can still stop acquisition. The SQLite allocation test used a safe local page limit. It did not model volume failure or power loss. Deferred storage is subject to free space. Dead or blocked slots require operator reconciliation. The worker budget is local, and the stress-test receiver did not contact Firebase. These tests establish offline and emulator behavior only.

**Recommended next task** — provide a read-only reconciliation report for dead events and blocked incident successors, with explicit evidence review before any future retry or disposition. Keep live deployment and owner-data migration separate from this review.

Stopped for Main Project Controller approval.
