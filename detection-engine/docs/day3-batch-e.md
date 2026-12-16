# FIREGUARD_DAY_3_BATCH_E_REPORT

D3-T06 · 16 December 2026 · Offline capacity and recovery verification

## 1. Executive summary

The current 10,000-row outbox **does not support** a disconnected three-room,
three-hour full-rate demonstration. The mixed profile stopped at 01:50:18.
All scheduled inputs committed at 50,000 and 75,000 across the tested profiles.
Use a proposed 75,000-row demonstration preset with explicit preflight checks.
The default remains unchanged. No production changes or Firebase integration.

## 2. Baseline

Version 0.2.0rc1, branch main at be00629798043190222220ef0034cf659b8f257e.
All 322 pre-existing tests passed before the benchmark in 12.39 seconds.
Batch A through D work remained in place. The [technical report](offline-capacity-verification.md)
contains the exact commands, 28 trial records, measurements, digest evidence,
failure analysis and future adapter proposal.

## 3. Exhaustion root cause

Each admitted reading can generate telemetry and separate incident, severity
and health records. Silence can generate additional health or severity
changes. Advisory fields ride inside envelopes. The single transaction
checks the count of pending **and dead** rows after inserting the group.
An overflow rolls back the room checkpoint and the entire group.
The detector may already have evaluated CRITICAL in memory, but the failed
runtime stops and the capture loop cannot continue. Prior rows survive.
An uncommitted reading requires an independently retained input for replay.

## 4. Accelerated offline results

The three simulated hours comprised 5,400 two-second slots per room.
Delivery was suspended throughout capture. No real sensor data or network
operations were used. Results below are pending counts after full runs.

| Rooms | Readings | Normal | Mixed incidents and missing values | Repeated sensor loss |
|---:|---:|---:|---:|---:|
| 1 | 5,400 | 5,404 | 5,431 | Not run |
| 2 | 10,800 | 10,808 | 10,862 | Not run |
| 3 | 16,200 | 16,212 | 16,293 | 48,240 |

Three-room mixed counts were 16,200 telemetry, 39 severity, 36 health and
18 incident envelopes. Nine opens, three escalations and six closes left
three active incidents. No dead rows arose during disconnected capture.
Churn alternated missing and available values after warmup. It is a stress
condition, not a forecast of normal incident traffic.

## 5. Capacity comparison

| Limit | Full runs out of 7 | Finding |
|---:|---:|---|
| 10,000 | 2 | Only the two one-room profiles completed. Three-room normal stopped at 01:50:58 and churn at 00:37:42. |
| 25,000 | 6 | Normal and mixed completed. Churn stopped at 01:33:54 with 24,999 rows. |
| 50,000 | 7 | Smallest tested all-pass limit. Only 1,760 slots remained after churn. |
| 75,000 | 7 | 26,760 slots remained after churn. Recommended dedicated preset. |

Six capacity stops were expected observations. Each preserved its committed
prefix. The 22 successful trials completed every scheduled reading.

## 6. Resource measurements

Three rooms, 75,000 slots. MiB units, sampled WAL maximum and acquisition
process peak working set. Wall includes reopen and any reconnection test.

| Profile | Main growth | WAL | Peak RAM | Readings/s | Case wall s |
|---|---:|---:|---:|---:|---:|
| Normal | 14.11 | 3.96 | 33.96 | 1,662 | 11.54 |
| Mixed | 14.22 | 3.98 | 34.12 | 1,769 | 17.57 |
| Churn | 51.50 | 3.98 | 34.17 | 1,321 | 33.86 |

The expanded benchmark completed in 133.58 real seconds with up to two
cases at once. All measurements are local software results. Recorder,
serial-port and cloud latency were excluded.

## 7. Restart and recovery

Each case surviving to minute 90 closed and resumed in another process.
Three-room mixed restored 8,154 queued records and three active critical
incident IDs. Graceful shutdown and later reopen were checked even on
capacity-limited prefixes. Following a simulated retryable outage the
75,000-row mixed and churn cases drained 16,293 and 48,240 messages in
6.356 and 16.666 seconds. Both ended with zero pending and zero dead.
The mock held all bodies in memory. Drain-process peaks were 97.63 and
235.18 MiB. Neither rate represents Firestore performance.

## 8. Event integrity

All 28 final prefixes passed canonical JSON, key, checksum and ordered digest
verification. Completed equivalent workloads matched across capacities.
Post-drain digests and incident state also matched. Tests covered wrong
ACK, ACK loss, exact retransmission, C01 rejection, transport retry, dead
retention, missing sensors, stale/offline transitions and critical replay.
The mock has no durable deduplication after receiver restart.

## 9. Recommended configuration

Expose the existing Config.outbox_limit as an opt-in Gateway parameter,
retain default 10,000, and select 75,000 with telemetry_every=1 for approved
three-room demos. The conservative four-envelopes-per-reading allowance is
64,800 before extra silent transitions and outstanding rows. Verify free
space including recordings and WAL, registered rooms, starting inventory,
remaining runtime and quota. Protect existing data. No silent dropping or
automatic queue reset. A 48,240-event backlog cannot fit a single 20,000-write
Spark quota day under the [Batch D model](cloud-cost-analysis.md).

## 10. Firebase readiness

Propose one bounded background SDK worker with one immutable request in
flight. Keep SQLite exclusively with its owning thread. Poll completion
without blocking acquisition, validate the key and original checksum, and
use finite RPC deadlines. Pause dispatch during sustained outages and
preserve uncertain outcomes on shutdown. The synchronous sender needs a
reviewed split between selecting work and applying the ACK. No adapter,
cloud account or notification was created.

## 11. Verification and errors

| Check | Result | Seconds |
|---|---|---:|
| Baseline | 322 passed | 12.39 |
| Focused capacity and Batch C contract tests | 28 passed | 0.60 |
| Expanded benchmark | 28 cases verified, six expected capacity stops | 133.58 |
| Full regression | 328 passed, zero failures | 11.01 |

No pytest warnings or skips reported. An exploratory run using the same
benchmark command with generated/d03e-01 saved 17 cases then exited 1 on
a psutil version attribute typo. Fixed and rerun in generated/d03e-02.
The expanded run exited 0 with six expected outbox_capacity diagnostics and
two deliberately deferred deliveries. No security settings or packages changed.

## 12. Files and Git state

- [New benchmark](../tools/offline_capacity.py), [six new tests](../tests/test_offline_capacity.py),
  [technical report](offline-capacity-verification.md) and this report.
- Two original sketches copied byte-for-byte from
  `D:\Final Year\Project Development\Ardruno` into the existing ignored
  secrets area. Treat originals as sensitive. Do not publish or stage them.
  These are local copies only. The separately named sanitized variant remains
  at the source. No compilation, upload, firmware changes or hardware use.
- Pre-existing tracked changes remain delivery.py and test_day3_contract.py,
  75 insertions and four deletions. Prior C/D reports remain untracked.
  Batch E adds four untracked review files plus ignored results and sketches.
  Git warned about LF to CRLF conversion on the two existing edits.
  No staged changes, commits or pushes.

| Workspace path relative to detection-engine | Verified SHA-256 |
|---|---|
| `secrets/firmware-originals/Room1/Room1.ino` | `07ea7a6722462d92f7b8a99d11f069a15e2e6f4591796c50de36ea3a560774ad` |
| `secrets/firmware-originals/main_unit.ino/main_unit.ino.ino` | `431ebd85f1dcebf02f15ecfc634cf0e9c20590958502fca8a95dc573b40d95e0` |

## 13. Remaining blockers

The Gateway still uses the 10,000-row default. Synthetic process restarts
cannot prove serial capture continuity, crash or power-loss durability,
cloud acknowledgement behavior or physical detection accuracy. Firmware
availability is resolved locally. Board compatibility, authorized sanitized
compilation and physical clearance remain separate tasks.

## 14. Next task

Seek approval for the opt-in Gateway capacity parameter, room and disk
preflight, queue occupancy reporting and a three-room mock capture rehearsal.
Retain the default, identity, schema, rule authority, ML policy and all 328
tests. Stop here pending Main Project Controller review.
