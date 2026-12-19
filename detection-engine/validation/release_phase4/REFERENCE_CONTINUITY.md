# Learned references across FG3 restarts

**Workstream B · Offline evidence.** All 1,000 compatible mature histories reproduced their per-channel centers and scales. The 800 adverse histories retained absolute critical detection. These checks cover authenticated synthetic histories and disposable SQLite files. A known device identity alone cannot establish physical sensor continuity or a safe training environment.

## Why recovery changed

[Phase 3](../release_phase3/results/reliability.json) showed that preserving a verified cursor and an incident still allowed relative evidence to disappear. After 30 warm readings, the same five-frame challenge at 33 °C and gas ADC 570 reached WARNING in continuous operation and remained UNKNOWN after a receiver or node restart. The values alone were insufficient to reproduce the room-relative trigger. The FG3 checkpoint now retains the admitted history separately from transient feature windows.

In [the Phase 4 controls](results/references.json), uninterrupted operation, receiver restart, node restart and both restarts all produced **UNKNOWN, UNKNOWN, WARNING, WARNING, WARNING**. This is equivalence for the specified suffix. A new generation or receiver still needs fresh observations to reconstruct trends and consecutive support. Restoration cannot certify current normality, fill a gap or authorize incident closure.

## State and admission

[Baseline](../../src/detection_engine/baseline.py) learns a vector per room. Each center is the column median. Each scale is the larger of the noise floor and 1.4826 times median absolute deviation. Both online and restored histories use the same calculation. The unchanged default minimum is 16 accepted samples with a rolling limit of 60 and a minimum interval of 2 s.

| Input in saved order | Accepted learning band, inclusive | Noise floor |
| --- | ---: | ---: |
| Temperature, °C | 10–35 | 0.5 |
| Relative humidity, % | 10–80 | 1 |
| MQ2, raw ADC | 10–580 | 20 |
| Optical, raw ADC | 1400–2400 | 35 |

The [monitor](../../src/detection_engine/monitor.py) scores against prior values before admitting an observation. Every channel must be usable and inside its band. Where a reference exists, absolute standardized deviation must be below 6. Interruptions, degraded readings, unresolved critical evidence, active incidents, guarded recovery and rule evidence including hold, context and opposing evidence inhibit learning. A partial training set cannot accumulate through repeated receiver opens or verified boot changes. No ML weights are trained or replaced.

## Storage and isolation

- The FG3 v5 checkpoint adds `learned_refs(room, body, seal)`. [Format 1](../../src/detection_engine/references.py) stores canonical JSON with a version, high-water wall time in milliseconds, issue, samples and a separate guard history. Each row carries elapsed seconds, wall milliseconds, verified generation, sequence, frame tag and the four observed values. Retaining raw points makes rolling eviction reproducible.
- A domain-separated per-room MAC covers the body, context, room, verified head tag and last observation time. [Checkpoint context](../../src/detection_engine/proof_store.py) enforces the enrolled source, environment, site, room-to-node and key bindings, acquisition and detector settings including polarity, runtime policies and model identity. Mismatches can refuse the entire checkpoint. A reference for a room outside verified enrollment is rejected.
- Decoding checks the seal, canonical structure and version, bounds on payload and row counts, causal timestamps, admission spacing, increasing coordinates within the verified head, tag format and head equality where applicable, and finite in-band values. It recomputes statistics from accepted points. This provides integrity within the trusted checkpoint and key boundary. It does not detect coherent rollback of the entire store or compromise of the host and keys.
- A verified transition saves the reference with the cursor, room and recovery state, evidence projection and any outgoing work in the same SQLite transaction. Evidence intake before proof is separate. An unconfirmed frame cannot update the learned model. The persistence contract applies to the FG3 runtime. The legacy path has no equivalent durable history.

## Health, age and response

Inspect `health()["freshness"][room]["reference"]` and the coverage indication together with incident and freshness records. A ready reference does not certify a fresh transport. Age is checked on restoration and before each verified score. It is not a background alarm.

| Condition | Behavior and operator action |
| --- | --- |
| Cold or learning | No mature relative assurance. Establish a supervised, independently verified normal environment before accepting a new baseline. Check progress to ready. |
| Restored or ready | Mature statistics are available. Verify the expected installation, polarity and clock before relying on continuity. Keep the original incident identity and pending evidence. |
| Expired | If the oldest point exceeds 900 s by elapsed **or** wall time, positive relative scoring from the old model stops. Exactly 900 s is eligible subject to other checks. A mature former model remains a veto on incompatible learning and recovery. Compatible observations still require normal gates. Investigate a persistent hold before any recalibration. |
| Clock rollback | Time below the saved wall high-water mark suspends learning and recovery. Investigate the clock. Allow trusted time to catch up and verify fresh relearning. Opening the receiver again retains the saved high-water mark. |
| Invalid or missing row for a verified head | That room enters quarantine. Learning and automatic clearance are blocked, the damaged record is preserved, and other rooms can continue. Absolute critical evidence still works. Preserve the closed store and audit trail, reconcile verified heads, pending deliveries, claims and active incident IDs before any authorized recovery. Never edit the row, reset the cursor or infer a clear from downtime. |

The 900 s limit is a software trust policy. Sensor aging and physical calibration have not been validated against that interval. A cold receiver can still learn plausible in-band contamination without an independent hazard signal. Replacing a sensor while retaining the same identity or operating with a consistently wrong clock can also defeat assumptions. A guard or an open incident may prevent autonomous relearning indefinitely. Keep degraded coverage visible and arrange supervised review.

## Migration and rollback

Use the offline [v4 upgrade](../../src/detection_engine/fg3_upgrade.py) only with a closed, consistent, sidecar-free v4 snapshot, independently recorded digest, matching configuration, identities and reviewer policy. Retain the original privately. Create a separate v5 target through `upgrade_v4` and verify the migrated heads, open incidents and pending work before transition. Migration seeds cold rows because v4 lacks this history. Require fresh, supervised qualification. No operational database was migrated here.

For rollback, stop intake and preserve both versions and new evidence. The previous binary requires its own compatible snapshot. After any progress on v5, a stale v4 copy could rewind replay protection, lose incidents or repeat delivery. Block cutover until an authorized reconciliation accounts for subsequent progress. No automatic downgrade is established.

## Evidence and limits

[Experiment](references_lab.py) · [Recorded results](results/references.json) · [Focused regressions](../../tests/test_phase4_references.py)

Two seeds (412090, 412091), 18 arms and 50 trials per seed and arm produced 1,800 distinct histories, 1,900 opens and 69,077 verified cycles with synthetic clocks.

| Perturbation | Histories | Observed outcome |
| --- | ---: | --- |
| Receiver, device, combined, offline gap, active incident, pending proof, full window, invalid sibling, repeated open and age boundary | 1,000 | 1,000 exact matches to independently derived centers and scales. 900 reached WARNING and 100 retained the prior critical peak and incident identity. |
| Elapsed or wall expiry | 200 | Expired |
| Backward wall clock | 100 | Rollback indicated |
| Incomplete training | 100 | Partial history discarded |
| Deleted, altered, earlier-head or incompatible format | 400 | Invalid and quarantined |

All 800 adverse histories accepted the subsequent 66 °C absolute critical override. The 700 expired, rollback and invalid histories also exercised the subcritical challenge. The 100 partial histories checked empty training state separately. Focused tests include wrong-room substitution, malformed resealed rows, mismatched key or polarity, clock recovery, clean relearning and an injected SQL abort before reference insertion with prior cursor verification and successful retry.

Median, p95 and p99 reopen times were 3.70, 6.59 and 7.09 ms. Verified cycle times were 0.84, 1.68 and 2.56 ms. The largest observed training payload was 5,969 bytes. The run used 85.17 CPU seconds over 106.11 wall seconds and peaked at 57.94 MiB. These measurements describe this host and workload. They exclude physical power interruption, storage wear, field timing guarantees and full database growth.
