# Computational validation

## Scope and method

Windows 11, 8 logical CPUs, installed Python 3.13.14. Historical inputs were read in place. New trials used synthetic data, in-memory monitors, mocked services or temporary SQLite stores. Assertions were enabled. The clocks, faults, schedules and scenario labels are controlled. OS scheduling, runtime secrets used internally by challenge generation, memory and exact file allocation can vary. Application code did not receive scenario labels. Selected experiments ran concurrently. Wall times below are per run and cannot be added to infer session duration.

| Experiment and raw evidence | Work, oracle and result | Wall s |
|---|---|---:|
| [Restart and timing](results/incident.json) | 130 original heads and the same 130 with first observation lost. 2,470 confirmed observations, zero first-delivered critical misses. Two 60,000-trial timing streams and 1,023 simultaneous three-room restart rounds. 3,072 accepted, 3,072 duplicates refused, 31 owner reopens, three incident opens. | 84.84 |
| [Transport](results/history/transport.json) | Seeds 14270000 through 14273599, four workers. 1,052,784 arrivals, 608,994 verified, all 161,337 critical arrivals returned as evidence, 93,362 verified critical, no ordering mismatch or known-retired acceptance under compliant responses. | 18.08 |
| [Protocol bounds](results/history/bounds.json) | 262,144 leaves, 299,592 prefixes, plus 531,441 order streams covering 3,188,646 decisions. No disagreements. Separate storage, bit-flip, framing and wrap models. | 5.54 |
| [Incident bounds](results/incident_states/state.json) | Independent integer clock model against actual Monitor. 262,144 six-event leaves, 299,592 prefixes. Zero disagreements, including 432 close edges, 495 continuations on branching paths and 216 retirements. | 40.25 |
| [Final SQLite replay](results/recheck/replay.json) | First 480 histories, 140,546 arrivals, 480 reopens. All 21,721 critical occurrences recorded across 18,300 distinct bodies, 15,012 critical verifications, 1,824 historical proof refusals, 250 unresolved at reopen. | 61.76 |
| [References](results/recheck/references.json) | 1,800 distinct histories, 1,900 reopens, 69,077 verified cycles. 1,000 exact independent statistic matches and 800 critical overrides on adverse histories. | 110.70 |
| [Sensor faults](results/recheck/fault_grid/sensors.json) | 12,990 non-nominal histories plus 360 intermittent paths. Active and inactive entries, three polarity settings, stale controls, deliberate stuck counterexample. | 8.86 |
| [Classification](results/sensors_classification.json) | Shared D04 generator and input digest. Two arms of 5,040 scenarios, each with 564,480 scheduled and 553,920 scored records. Two workers. | 175.12 |
| [Review and packet tests](results/operators.json) | All 5⁵ review paths and reopened journals. Additional 30,000 packet timings, journal cuts and flood test. | 106.09 |
| [Prior crash points](results/history/crashes.json) and [v5 boundaries](results/recheck/migration_v5/persistence.json) | 5 + 9 deliberate exits and version checks. Two more review exits in the previous row. | 3.25 + 12.32 |
| [Delivery](results/recheck/delivery.json) | Ten loss patterns × three sampling choices. Six projections with daily outages of one minute, one hour or six hours. A separately measured local mock. | 72.99 |
| [Dense timeline](results/horizon.json) and [durable profile](results/checkpoint_profile.json) | 3,888,000 monitor calls. Separate 3 h full SQLite and 30 d sparse SQLite trials. | 375.72 + 81.40 |

The replay is a subset of the transport schedules with a different proof policy. The two runs are not independent samples. Rechecks of [earlier replay](results/history/replay.json), [references](results/references.json), [sensor grid](results/sensors.json) and [delivery](results/delivery.json) are retained without counting the same cases again. CPU time summed across transport workers was 62.67 s, peak worker 44.31 MiB. Final replay used three workers, 143.11 worker CPU seconds and 46.12 MiB largest worker. Classification used 322.41 worker CPU seconds. Memory values describe individual processes.

## Oracle boundaries

[Incident enumeration](state_lab.py) starts after a critical and three eligible readings. It branches over clean, rapid, exact deadline-boundary, critical, invalid, generation change, gap and review hold. It checks every prefix against an active, guarded or retired oracle and an independent quarter-second clock. It bypasses the wire gate, so a restart here means a supplied verified classification. [Signed races](incident_lab.py) instead run the actual gate with explicit visible versus hidden supersession and deadlines. The receiver model passes, while [physical finality fails](INCIDENT_INTEGRITY.md).

[Protocol transport](../restart_phase2/transport.py) uses generated ordinal and retirement labels outside the receiver. [SQLite replay](../restart_phase2/replay.py) deliberately replays historical schedules with independent proof availability. Loss before reception or before the first durable commit is outside a recorded-occurrence guarantee. A held advisory cannot be equated to successful current detection.

## Comparable detection results

![Rule rate comparison](figures/rules.svg)

The [adapted scorer](classification_lab.py) retains D04 labels, rules and advisory artifact. A guarded continuation reuses the existing ID. Both arms have identical input block hashes, and legacy row metrics reproduce D04. FG3 uses instantaneous proofs in this comparison. Real RF and storage delay are excluded.

| Any-event rule score | Legacy | FG3 |
|---|---:|---:|
| TP / FP | 56,883 / 40,735 | 61,351 / 45,040 |
| FN / TN | 28,408 / 427,894 | 23,940 / 423,589 |
| Matched events / total | 2,639 / 3,600 | 2,780 / 3,600 |
| No matched onset | 961 | 820 |
| Median matched delay | 8 s | 6 s |
| Median observed clearance delay | 6 s | 8 s |
| Nuisance starts | 539 | 569 |

Recall improved by 5.24 percentage points, precision fell by 0.60 points and the false-positive rate rose by 0.92 points. 51 resumption edges reused an ID. The repeated-event subset lost 23 matches and all 240 blackout events remained unmatched. A sustained alarm can hide a second rising edge in the scorer. A matched onset is distinct from incident identity. See [fault analysis, FNR, latency tails and censoring](SENSOR_RESILIENCE.md). No physical accuracy, field failure probability or confidence in safe actuation follows from this distribution.
