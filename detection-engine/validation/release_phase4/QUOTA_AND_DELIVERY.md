# Quota and delivery resilience

**C · CONDITIONAL PASS** for protected sampling and the local cap. **D · CONDITIONAL PASS** for bounded mock outages and durable recovery. **FAIL** for uninterrupted full-rate export or sustained disturbance at the existing budget. These findings apply to the v2 outbox. [FG3](../../src/detection_engine/restart.py) refuses cloud delivery and remote status. No live usage was measured.

## Three-hour demand

[The experiment](delivery_lab.py) reused the [D04 traces](../d04/results/quota_curve.json) with the pinned hybrid advisor, three rooms at two seconds per tick and 5,400 ticks. Ten loss patterns × three policies give 30 demand profiles. The policies share inputs. Every full envelope count matched D04 and all traces had 36 incident opens. A profile includes one marker and the requested reports before retries, outages or enforcement. The earlier baseline budgets 720 reports. The steady estimate assumes immediate acknowledgements and uses room state as a proxy for eligibility.

| Policy on healthy quiet readings | No loss | Worst loss | Profiles above 18,000 | Maximum at fixed 15 s status |
|---|---:|---:|---:|---:|
| D04 every reading and fixed status | 17,071 | 19,150 | 5/10 | 19,150 |
| Every reading and adaptive status | 16,908 | 19,150 | 3/10 | 19,150 |
| Every second sequence, protected | 9,051 | 13,939 | 0/10 | 13,939 |
| Every 30th sequence, protected | 1,719 | 9,256 | 0/10 | 9,256 |

Worst demand occurs with three silent ticks per room every 30 seconds. The protected 30th-sequence policy still sends 3,066 telemetry records, **3,234 health changes**, 2,163 severity changes, 72 incident changes, 720 reports and a marker. Repeated health changes carry evidence. Removing them would understate the failure. Even without telemetry or status this pattern creates **43,752 transitions/day** if repeated eight times. A 100-unit reserve cannot bridge that gap.

[Runtime](../../src/detection_engine/runtime.py) and the [gateway options](../../src/detection_engine/gateway.py) require explicit `--protect-telemetry` with positive `--telemetry-every N` for this policy. The [selection predicate](../../src/detection_engine/outbox_v2.py) keeps available readings on an incident, transition, degraded state or non-normal severity. Only quiet readings use sequence modulo N. Missing samples produce no invented telemetry. Transition envelopes remain independent. The default interval zero disables telemetry. Plain interval sampling lacks this protection. The opt-in flag changes the checkpoint policy identity. Use a fresh approved binding and checkpoint for a different policy, preserve prior rows and finish or reconcile their delivery separately. The v2 schema and receipt contracts did not change.

[Status](../../src/detection_engine/runtime_status.py) is a replaceable projection with a 35 s lifetime. A successful healthy report permits a 20 s interval only while acquisition, detection, storage and sync are healthy, no incident is active and all queue counts are zero. Otherwise the normal interval is 15 s, subject to owner polling. One queued report can replace another. Following a slow adapter setup, the publisher checks freshness again and selects the newest waiting snapshot. An RPC already in progress can finish late. Readers must honor expiry. Event rows never use this channel.

## Accounting and ordering

- [The project ledger](../../src/detection_engine/quota.py) reserves before a write attempt, including a marker, status, retry or potentially lost response. No refunds. The default is 18,000 per Pacific day. At 17,900 only transitions and markers can consume the last 100. A cap stop, boundary pause, clock anomaly or ledger failure must be investigated. The ledger cannot observe unrelated writers or reads. The separate worker allowance counts dispatch attempts, including local refusals. Cancelled unsent lookahead releases only that allowance.
- [The background worker](../../src/detection_engine/background.py) sends one request at a time and spaces starts using monotonic time. The SQLite owner can supply up to three immutable snapshots at once. A negative, malformed, mismatched or uncertain response cancels the remaining batch. The owner must poll to apply results and refill. Multiple SDK workers would complicate ordering and ambiguous retries. A blocked RPC or a stopped owner can still stall delivery. Earlier selected telemetry can precede a newly arrived incident.
- Incident, severity and health changes share an ordered lane. A persisted streak gives an eligible sample a turn after seven transition acknowledgements, outside reserve mode. There is no dedicated incident subquota. A waiting retry fences its own room and lane. A terminal transition fences later transitions for that room. Ordinary retryable failures back off for 1, 2 and 4 s before a fourth failure becomes terminal. A known content conflict becomes terminal immediately. Service, permission, configuration, quota and ambiguous deadline failures pause the worker for review. Storage sync errors require verified reopen.
- [Receipt creation](../../src/detection_engine/firestore_emulator.py) uses the stable event key. A duplicate requires exact equality of the stored receipt including canonical body, checksum and projections. A matching ACK lets the owner atomically update the streak and delete the exact row. A crash between remote commit and local deletion leaves replay work. This protects accepted content under the tested assumptions, without a guarantee of one RPC per event.

### Counterexample found during review

Fill four admitted slots with room A transitions. Put A's head into terminal failure or future retry. Queue a critical incident for room B. Previously, an exchange that could only displace telemetry left B fully deferred even when three admitted A followers had never been attempted. The fix exchanges blocked, untouched followers first, preserving their positions and bodies and leaving the failing head in place. It also stops lookahead at an owed deferred sample turn. [Targeted regressions](../../tests/test_phase4_delivery.py) cover both failures in ordinary and reserve modes, ordered reopen, turns 8 and 16, admission rollback, bad ACKs, shutdown, low disk space and status replacement during setup.

If every slot is dead or already attempted, exchange may be impossible. The exchange admits independent transitions only. A telemetry-only tail can remain deferred behind a full set of fenced transitions until a slot opens. This is a limit of the fairness policy, which depends on eligibility. Wait for a due retry or follow [read-only reconciliation](../../docs/dead-event-reconciliation.md). Never erase the blocked head to free space.

## Direct measurements with local mocks

[The post-review run](results/recheck/delivery.json) used temporary SQLite files and a mock receiver. Its demand profiles and seeded projections match the [first run](results/delivery.json). Wall time was 72.99 s, CPU time 54.58 s and peak process memory 61 MiB.

| Check | Observation |
|---|---|
| Same 13 bursts of three owner polls over about 12 s as [D04](../../docs/day4-advanced-validation.md) | Previously 13 starts and 12 collected ACKs. Now 36 starts and 36 ACKs from 48 initial rows in 12.0036 s, or 2.9991 ACK/s. Median start spacing 344 ms. The minimum passed the 3/s pacing assertion with 1 ms tolerance. |
| 600 local rule-mode observations with SQLite and protected interval 30 | Processing P50/P95/P99 0.996/1.527/2.099 ms, maximum 3.294 ms. The closed file at the first cut was 151,552 bytes. |
| Outage, first committed reply lost, reopen and a further 27 observations | All 84 initial rows survived the cut. Three incidents remained active. A synthetic cap of 30 with six reserved charged 11 telemetry, 9 health, 7 severity and 3 incident attempts. One replay yielded 29 unique receipts, including all three incidents. 106 rows remained queued after reserve mode and daily stop. Every initial key was accounted for, with no final pending/received overlap. |

The small ledger exercises exhaustion quickly. The operational cap is unchanged. Mock timing excludes network delays and cloud service variability.

## Accelerated availability limits

Each row is one seeded 30-day simulation with a nested day-7 checkpoint. Repeated input patterns, integer seconds, 24-hour days, a two-minute exclusion on each side of midnight and one daily outage beginning two hours into the day are assumptions. The model permits three event attempts per second, one initial marker, 15–20 s status and a 1/200 chance of a committed event losing its reply. It assumes reviewed resumption after 30 s and fresh daily allowance. Actual workers pause for intervention. There are no terminal conflicts, host contention, daylight-saving changes or finite disk in this model.

| Input | N | Daily outage | Seed | Queued day 7 | Queued day 30 | Incident records queued day 30 | Peak daily reservations |
|---|---:|---:|---:|---:|---:|---:|---:|
| No loss | 1 | 1 min | 441770 | 794,216 | 3,403,393 | 469 | 18,000 |
| No loss | 30 | 1 h | 441771 | 6 | 9 | 0 | 13,646 |
| No loss | 30 | 6 h | 441772 | 6 | 6 | 0 | 12,726 |
| Worst loss | 1 | 1 min | 441850 | 910,610 | 3,902,145 | 11,406 | 18,000 |
| Worst loss | 30 | 1 h | 441851 | 356,964 | 1,528,143 | 11,334 | 18,000 |
| Worst loss | 30 | 6 h | 441852 | 356,754 | 1,527,944 | 11,298 | 18,000 |

Incident counts are envelope counts including changes. The model checked ACKs plus remaining rows against offered events and separately against offered incident records. Peak nominal protected queues were 417 and 2,325 at one and six hours of outage. Lower demand during longer outages partly reflects unavailable status reporting. The seeds differ across scenarios, so differences cannot be attributed solely to outage length.

Across 30-day runs, event attempts per ACK ranged from 1.00476 to 1.00504. In the worst-loss one-hour case, 540,000 reservations covered 522,826 event attempts, 17,173 statuses and a marker. Subtracting 2,569 duplicate readbacks gives 537,431 modeled successful writes. The 19,743 modeled document gets cover the sender marker, published-status marker checks and duplicate reads only. **Reads are understated.** A real Reporter can check the marker before a refused reservation. The same run blocked 147,947 status attempts. Metadata, authentication traffic, listener reads, reconnects, competing writers and extra marker checks require separate accounting.

## Operating decision

1. For a separately approved, time-limited v2 rehearsal, prefer protected sampling and budget the fixed-status case plus retries, previous use and reserve. Reject an envelope estimate that cannot fit. Reduce duration or keep evidence local. Full-rate continuous operation fails even on nominal inputs.
2. Monitor oldest age, admitted/deferred/dead counts, pause reason, disk margin and projected time to exhaustion. Admission bounds memory and active work. Deferred rows still consume disk. Runtime status samples disk space at most once every five seconds when checked and reports pressure at 16 MiB free or less, or on an unknown reading. This warning is no space guarantee. Provision capacity using observed peak growth, sidecars and recovery copies. Restore space well before the warning threshold.
3. Cloud failure alone leaves local detection running while local persistence is available. If a checkpoint cannot commit, stop relying on further capture, preserve the last durable state and sidecars, restore verified storage and reconcile before resume. No bounded disk can cover indefinite interruption. A remote view may expire during a quota stop.
4. Block sustained export until capacity, read budget, transition load and recovery throughput are approved and tested under realistic contention. Treat a different service tier or an audited alternative archive as a separate architecture and authorization decision. Keep critical records intact.
