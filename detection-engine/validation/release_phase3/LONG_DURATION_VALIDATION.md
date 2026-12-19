# Accelerated reliability

Three workloads answer different questions. The week is simulated time with nested checkpoints. No continuous physical soak or cloud measurement occurred.

## Confirmed traffic

[Duration run](results/duration.json) exercises real frame decoding, signed exchanges, Gate, and Monitor in memory at two-second cadence in three rooms. All restart together every six hours. Each room receives a staggered three-sample hot episode hourly, one invalid humidity sibling during that episode and one missing gas reading during recovery. No proof loss or SQLite in this arm.

| Elapsed | Verified | Hot | Opens / closes | Missing held | Generation changes by room | Sampled p50 / p99 µs |
|---|---:|---:|---:|---:|---:|---:|
| 24 h | 129,600 | 216 | 72 / 72 | 72 | 9 | 124.7 / 583.8 |
| 72 h | 388,800 | 648 | 216 / 216 | 216 | 33 | 114.9 / 418.6 |
| 168 h | 907,200 | 1,512 | 504 / 504 | 504 | 81 | 134.6 / 615.3 |

All hot samples were critical. No open incident remained at a checkpoint. Timings sample every 101st tick per room, including synthetic serialization and the reply helper. 8,982 timings at seven days. Wall 164.18 s, CPU 154.86 s, peak working set 47.38 MiB. This does not measure end-to-end RF latency or certify absence of leaks in long-lived processes.

## Durable exposure to interrupted proof

[Separate sparse SQLite run](results/reliability.json) sends one hourly burst per room, with a hot confirmation, a second missing critical proof, seven subsequent normal confirmations and silence. The receiver reopens at day boundaries. All three initial incident IDs persisted. Waiting for reconciliation is intentionally unbounded.

| Elapsed | Active | Unresolved | Admitted / deferred | Main DB bytes after reopen |
|---|---:|---:|---:|---:|
| 24 h | 3 | 72 | 12 / 783 | 1,191,936 |
| 72 h | 3 | 216 | 12 / 2,367 | 3,416,064 |
| 168 h | 3 | 504 | 12 / 5,535 | 7,868,416 |

The [three-hour dense SQLite benchmark](results/history/scenarios.json) compared 16,200 snapshots and advisory results against legacy controls, all equal. It queued 16,350 envelopes, used 19,939,328 database bytes plus 4,194,192 WAL bytes and reopened in 0.462 s. Verified processing p50/p95/p99 was 1.079/1.968/4.876 ms. Initial critical signaling p99 was 1.352 ms. Process peak 61.75 MiB, wall 79.75 s including other scenarios. Multiplying the measured main file by 56 suggests about 1.12 GB over a week offline at that mix. This is a planning estimate. Allow additional WAL, checkpoints, audit, temporary space and backups. Admission limits do not cap disk growth.

## Delivery and quota

![Throughput versus poll cadence](results/poll.svg)

A real background worker and v2 SQLite outbox began with 141 rows. The 30-second virtual schedule waited for each mock ACK to be available before the next poll. Polling every 2,000 / 1,000 / 250 / 50 / 10 ms completed 15 / 30 / 60 / 86 / 89 receipts. The rate setting is a ceiling. Slow owner polls and synchronous SDK delay constrain actual throughput. The combined reliability harness took 6.99 s with 53.41 MiB peak. Before authorizing a worker, qualify an idle owner poll at 50 ms with realistic blocked SDK and input loads. No extra thread was attached to the owner.

![Projected backlog](results/queue.svg)

Hypothetical v2-like export, separate from the disabled FG3 transport. Two-second buckets, three sends/s maximum, one marker, 15-second status cadence, assumed daily 02:00–08:00 Pacific outage, explicit resumption, no DST change, no failed billable attempts and a two-minute reset guard on both sides. Priority-first approximation, excluding the worker fairness rotation and pause delays. 18,000 daily reservations with 100 protected. Measured envelope counts feed this projection.

| Horizon | Full-rate event demand / delivered | Full-rate ending backlog | Every 30th demand / delivered | Every 30th backlog |
|---|---:|---:|---:|---:|
| 24 h | 130,221 / 17,384 | 112,837 | 4,941 / 4,932 | 9 |
| 72 h | 390,677 / 52,604 | 338,073 | 14,837 / 14,828 | 9 |
| 168 h | 911,589 / 123,044 | 788,545 | 34,629 / 34,620 | 9 |

Full rate consumes 126,000 weekly attempts including 2,955 reports and one marker. It blocks 27,173 scheduled reports and leaves 467 priority events undelivered. Sampling every 30th projects 64,749 attempts including 30,128 reports and one marker, at most 9,252 in a day and peak event queue 1,240. This sampling option is experimental only. The projection omits listener reads, retries, duplicate checks and other clients. A clean marker startup may need a read per writer and conflicts require extra reads. Never infer that actual free-tier usage is safe from this ledger alone.

## Reliability decisions

- After 30 training samples and five at 33 °C and gas 570, the continuous control produced WARNING. Receiver reopen and node restart each produced UNKNOWN. Persisting or reusing a potentially contaminated reference requires a separate design with age, sensor identity, boot policy and fault validation. The observation is a sensitivity difference, without a physical fire label.
- Unknown optical polarity, permanently unavailable gas and invalid humidity each held a confirmed incident for all 100 subsequent readings with degraded health. Preserve conservative clearance. Commission polarity per device and require an approved fault procedure.
- A page-scoped monotonic clock now prevents rollback from reviving an expired status while the page remains loaded. Node tests cover frozen wall time, rollback and jumps. A reload, suspended platform clock, forward correction or already-wrong initial time still needs independent trusted time. Source age remains unknown for queued telemetry.
- Disk backlog, priority starvation, operator capacity, scheduling and evidence retention require operating limits. No automatic deletion, reference migration, export, quota increase, optical default or new detection threshold was enabled.
