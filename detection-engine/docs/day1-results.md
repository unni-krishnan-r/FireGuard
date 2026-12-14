# FireGuard Day 1 implementation report

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

14 December 2026 · Member 1 · Offline Phases 10–14 and handover 15A

Keep rule severity and incident control independent of the model. In this
experiment, hybrid review reduced median time to first matched flag by 5.43
simulated seconds, with six extra nuisance starts and one extra duplicate.
The score is uncalibrated. Neither a low score nor absent measurements establish
safety. No hardware, real training labels or live backend were used.

## Dataset, selection and reproducibility

[Protocol and event definitions](evaluation-protocol.md) ·
[Engineering and security notes](release.md) · [PowerShell commands](../README.md)

| Partition | Runs | Scheduled | Delivered | Other script | Fire-like script |
|---|---:|---:|---:|---:|---:|
| Train | 450 | 67,500 | 64,972 | 63,144 | 1,828 |
| Validation | 120 | 18,000 | 17,263 | 16,770 | 493 |
| Held out | 150 | 22,500 | 21,402 | 20,722 | 680 |
| Total | 720 | 108,000 | 103,637 | 100,636 | 3,001 |

15 scenarios, 150 ticks per run, generation seed 731. Unique room, seed and run
groups were assigned before preprocessing. Independent monitors prevent window
overlap. The target is a scripted active interval. Half of test runs stress
lower intensity and higher noise with more frequent interference and loss.
All splits share signal templates, so these numbers may reward learning
the simulator. Treat the test set as consumed for future model selection.

Training took 8.16 s including feature extraction, eight validation trials,
a reduced-input comparison and portable scorer verification. A bootstrap
Random Forest in NumPy selected 32 trees, maximum depth 9, minimum leaf 6,
seed 104 and review cut 0.25. Validation positive F1 was 0.9492, compared
with 0.9173 using only current values and missing indicators, 0.6150 for
rules and 0.6552 for hybrid. The top weighted Gini reductions were current
temperature (15.8%), gas ADC change (9.2%) and gas ADC trend (9.0%).
Importance describes simulated splits and does not establish causation.

The local artifact is `generated/lab/fit/forest.model.json` (108,770 bytes).
Format `fireguard-forest-1` stores 32 ordered causal inputs, train-only
medians, the class order in the table, fixed falling optical profile, tree
arrays, software versions and provenance. `selection.json` and `metadata.json`
are alongside it. Expected model SHA-256 from this run is
`38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.
The clean, pinned second environment reproduced the corpus and model byte
for byte. Both evaluations had identical classification and episode results.

## Held-out records

Matrices have true classes in rows and predicted classes in columns, other
first. Of 21,402 delivered records, 20,535 were eligible to issue an ML score.
The remaining 867 contributed no ML flag. The rule path remained available.

| Review screen | TN / FP | FN / TP | Positive P / R / F1 | Other P / R / F1 | Macro / weighted F1 |
|---|---:|---:|---|---|---|
| Rules | 20,239 / 483 | 149 / 531 | .524 / .781 / .627 | .993 / .977 / .985 | .806 / .973 |
| ML comparison | 20,707 / 15 | 89 / 591 | .975 / .869 / .919 | .996 / .999 / .997 | .958 / .995 |
| Hybrid | 20,224 / 498 | 95 / 585 | .540 / .860 / .664 | .995 / .976 / .986 | .825 / .975 |

![Positive F1 and matched event fraction by screen](comparison.svg)

Always-other F1 was 0, the depth-one training comparator scored .566 and
WATCH-or-higher scored .355 on the positive class. Shifted-run F1 for
rules, ML and hybrid fell to .591, .882 and .634. On the 2,947 degraded
records, 27 were positive. The three screens missed 3, 9 and 0 of those
records and raised 377, 3 and 380 other-script flags, respectively. These
small subgroups offer limited evidence.

## Matched review episodes

The first rising edge inside each of the 20 scripted intervals matched
the event. Additional in-interval starts were duplicates. All other starts
counted against 12.683 scheduled room-hours. An episode can span silence.
These measures describe review flags. Only the rules own actual incident IDs.

| Screen | Matched / missed | Duplicate | Nuisance | Per room-hour | Median / p95 delay (s) | Median duration (s) |
|---|---:|---:|---:|---:|---:|---:|
| Rules | 20 / 0 | 0 | 10 | .788 | 15.09 / 27.99 | 84.40 |
| ML comparison | 20 / 0 | 5 | 6 | .473 | 7.10 / 13.81 | 69.11 |
| Hybrid | 20 / 0 | 1 | 16 | 1.262 | 9.66 / 18.02 | 80.33 |

![Matched delay and nuisance rate](tradeoff.svg)

All three screens matched the 14 events in runs with delivery loss. A run
can lose data outside the event. The generator often exposes an early ramp
before an outage. Total obscuration is unproven.

Validation WATCH-or-higher flagged 7/8 cooking, 8/8 optical, 2/8 noise and
8/8 saturation runs. Using WARNING-or-higher for review gave 0/8, 0/8, 0/8
and 8/8. Hybrid gave 1/8, 0/8, 0/8 and 8/8. On test, WATCH-or-higher still
flagged 7/10 cooking and 10/10 optical runs. Neither stricter screen started
nuisance reviews in cooking, optical or noise. Saturation accounted for all
10 rule nuisance starts. All six ML nuisance starts were temperature-only.
Hybrid retained both groups. Critical evidence remains visible even when a
sensor is suspect. Do not suppress it based on these script labels.

Machine-readable results on this workstation are in
`generated/lab/verified-eval/` with `metrics.json`, `classes.csv`,
`episodes.csv`, `importance.csv` and both SVG charts. The clean evaluation
took 7.10 s through metric computation. Separately timed portable scoring
of all test vectors took 0.341 s (15.92 µs/vector), excluding extraction.
Streaming and batch flags and score eligibility matched on every held-out row.

## Execution and recovery

Windows AMD64, Intel Core Ultra 7 258V, CPython 3.13.14. Accelerated single
consumer with generation, parsing, monitoring and hybrid scoring. The stress
runs exclude persistence and transport. Peak is the Windows process peak
working set. Retained size estimates only the monitor's Python object graph.

| 15-room run | Delivered | Elapsed (s) | Records/s | Peak bytes | Retained bytes |
|---|---:|---:|---:|---:|---:|
| Routine | 10,440 | 1.198 | 8,717 | 46,395,392 | 374,316 |
| Extended | 1,004,940 | 121.206 | 8,291 | 46,108,672 | 381,708 |

The extended run scheduled 1,005,000 ticks across rooms, including 60 withheld
samples. It produced 1,004,856 inferences with zero scoring failures. The
64-item queue caused 15,703 flush-and-retry cycles. There were 8 opens, 2
escalations, 8 closes, 36 other severity transitions and 9 health changes.
No active incident remained. One scripted event window per room limits what
this long steady-state test proves. It cannot establish wall-clock endurance,
disk throughput or performance under sustained incident churn.

The three-room timed demo delivered 432 of 450 records in both modes. Rules
flagged 25 snapshots and hybrid flagged 27. Both had 13 transitions, including
one WARNING open at 82 s, CRITICAL escalation at 110 s and close at 164 s.
The same incident survived loss. The mock failed once, then acknowledged
28 distinct messages across four kinds with zero pending or dead. The
separate standalone rule and hybrid databases each retained 19 unsent
messages by design. CSV replay processed 432 and saw 11 transitions because
it lacks the original outage clock. Three last-committed HEALTHY readings
in the demo describe data quality only. Recovery starts learning cold.

## Release readiness

- [x] **Offline software** — 124 original tests including all 22 telemetry
  fixtures plus 38 new tests. Reproducible training, replay, bounded processing,
  trusted loading, fallback, corruption checks, rollback, restart, capacity
  refusal, deterministic faults and isolated mock demonstration.
- [x] **Mock only** — timeout, truncated serial frame, disconnect, retry and
  cleanup with an injected device. Local outbox, wrong ACK, retry exhaustion,
  deduplication and recovery with an in-memory receiver.
- [ ] **Hardware blocked** — confirm board and toolchain builds, native ABI
  offsets, sender and receiver identity and radio channels. Capture real
  timestamped serial bytes including warm-up, NaN, reboot and disconnects.
  Review electrical safety with the hardware team. Obtain calibration records
  and verify sensor conditioning, ADC limits, optical direction and drift.
  Measure multi-node delivery, queue overflow, outage and restart behavior.
  Independently verify local warning operation without the PC or network.
- [ ] **Evidence blocked** — obtain independently labelled physical sessions
  across rooms, nuisance sources and faults. Agree evaluation criteria before
  a new held-out comparison. Review persistent storage security, supervision
  and failure recovery under actual operating conditions.
- [ ] **Backend blocked** — agree the [Member 2 proposal](member-2.md),
  identity, authentication, retention, timing and durable acceptance. A real
  transport and authorized integration tests remain outstanding.

**Disposition** — ready for an offline academic demonstration. Phase 15 is
open. No production or fire-safety readiness is claimed.
