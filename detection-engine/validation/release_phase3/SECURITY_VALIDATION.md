# Security and fault-injection results

**PASS for the tested signature, replay and evidence controls. FAIL for absolute freshness at gateway receipt.** These are synthetic tests under an uncompromised key and a compliant latest-only responder. They do not establish device security, human identity or physical timing.

## New observations

![Response and delivery timing](results/radio.svg)

[Seed 310402](results/security.json) includes 30,000 exchanges. Sampling age was uniform over 0–2,300 ms, each subsequent leg over 0–700 ms, and restart time over 0–3,000 ms from sampling. Supersession occurs at the first restart or the two-second sample boundary. For a post-response change, half the trials in expectation expose the newer packet before the old answer. The model treats equality with the receipt instant as simultaneous. These distributions are stress choices, with no field probability interpretation.

| Check | Observed result |
|---|---|
| No answer possible at the latest-only responder | 16,830 |
| Responses produced, cross-room substitution refused | 13,170 of 13,170 |
| Response expired or superseded in transit | 3,097 |
| Verified and current at signing | 10,073 |
| Still current by the simulator's receipt clock | 8,646 |
| Changed before receipt without intervening notice | **1,427**, including 863 restarts and 564 newer samples |
| Same body, constant random draw, 256 receiver epochs with 32 challenges each | 8,192 distinct challenges, 8,191 preceding proofs refused, counter exhaustion stopped |
| 20,000 data/proof mutations, one to six distinct flipped bits | 14,777 rejected, 5,223 untrusted observations, zero authenticated mutations |
| Review action exploration | All 625 length-four paths over acknowledge, later verification, reconcile, repeat body and reopen. 2,500 prefix assertions against a separate state model. 414 accepted or exact retries, 586 refused, 500 reopens. |
| Power-cut proxy for journal transaction | Forced child exit after row insertion before head update retained one hold. Exit after commit retained zero. Retry produced exactly one ACK and one disposition in both cases and left the incident active. |
| Flood and persistence error | 4,097 open bodies, 82 pages, 2,048,000 B after reopen, one challenge and outbound line for the room. A competing owner failed. Injected SQL abort stopped the receiver. The prior 4,097 rows survived. |

The packet mutation arm measures data corruption sensitivity. It does not provide a source-mutation score. The write-abort trigger simulates a failed insert, without filling the workstation disk. The owner model exercises serial interleavings, exclusive-owner rejection and process exits. It does not assert arbitrary thread safety.

### Incident counterexample

[Executable witness](boundary.py) · [Recorded result](results/boundary.json)

A confirmed hot sample opens an incident. Three clean samples follow. The node signs the fourth clean sample at +100 ms. In the hidden arm a restart occurs at +200 ms. The valid old response arrives at +500 ms and closes the incident. The new critical reading appears at +600 ms and its confirmation at +650 ms opens a different incident. A control with no reset has the same inputs until closure. In the visible arm the newer frame arrives at +250 ms and cancels the proof. The original incident remains active.

The timing of a hidden reset is model ground truth. The application has no corresponding input. Extending the nonce, adding one more round trip or reducing the deadline cannot prove absence of change after the last response. Do not authorize a physical all-clear from this signal. The controller must choose an explicit response-time evidence contract and independent clearance interlock, or require latched operator-authorized closure. This would change recovery behavior and needs a separate decision. No such behavior was introduced.

## Reproduced controls

- [Bounded exploration](results/history/bounds.json) covered 531,441 ordering streams, 3,188,646 decisions, 262,144 protocol leaves, 50,715 timing-grid cases, 1,216 individual bit faults and 316 split/disconnect cases. No reported order or protocol model mismatch. Generation storage model covered 65,536 paths, 524,288 attempts and zero confirmed reuses. It cannot detect coherent rollback. Sparse rollover checks covered 734 timer wraps and generation rotation.
- [Transport](results/history/transport.json) used seeds 14,270,000–14,273,599. 1,052,784 arrivals, 141,070 simulated retired arrivals, 124,133 explicitly classified retired, 152,730 lost, 57,402 lost challenges, 50,523 lost replies, 124,127 replayed proofs and 11,779 corrupted data frames. Zero confirmed already-retired arrivals under this model, zero ordering mismatches. All 161,337 critical arrivals returned evidence to the caller. This arm exercises Gate without SQLite and excludes the separate post-reply race.
- [SQLite replay](results/history/replay.json) uses the first 480 seeds. All 1,824 mismatched historical replies failed. [Classification](results/classify.json) independently joined exact raw bodies to acquisition ordinals. [Five separate exit points](results/history/crashes.json) recovered the prior or complete new group. A cut before the first durable evidence write needs replay and can still lose a non-retransmitted packet.
- [Three-room scenarios](results/history/scenarios.json) cover 256 simultaneous resets per arm and 63 receiver reopens. Three incidents closed with varying good readings, zero with stuck channels. Ten critical advisories survived an interrupted proof burst and no incident cleared while held. The full regression adds identity mismatch, boot conflict, storage fault, stale requests and invalid signature checks.
- [Queue analysis](results/audit.json) covers each initial occupancy and simultaneous bursts of 0–64 packets without service. Overflow occurs in 310 of 325 RoomNode combinations and 1,134 of 1,365 MainUnit combinations. This is an upper-stress occupancy model. Counters diagnose loss without restoring a dropped frame. The [bench matrix](HARDWARE_ACCEPTANCE.md) requires actual radio measurements.

## Runtime and reproducibility

Wall seconds and peak MiB are in each JSON. New security run 21.26 s and 87.95 MiB, boundary 0.126 s and 53.75 MiB, classification 57.27 s and peak worker 46.04 MiB. Transport 43.78 s and peak worker 43.9 MiB, replay 50.48 s and peak worker 45.89 MiB, bounds 10.61 s and 48.09 MiB, crashes 6.52 s and parent 49.07 MiB. Peaks are process observations, not sums across workers. Challenge bytes vary except for explicit fault injection. Seeds fix workload schedules. [Reproduction instructions](README.md).
