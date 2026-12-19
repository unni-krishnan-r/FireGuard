# Incident integrity across an unseen restart

**The original split is corrected. A timely signed response can still describe an obsolete boot.** A historical close cannot authorize an all-clear indication, an actuator reset or automatic silencing.

## Root cause

A RoomNode measures a sample and later signs a response for the sample it still considers current. The gateway relays bytes. [Gate](../../src/detection_engine/proof.py) checks the enrolled room, generation, boot, sequence, body and outstanding request against receiver time. A verified exchange advances the transport cursor. Previously [Monitor](../../src/detection_engine/monitor.py) counted the fourth clean reading as sufficient for immediate close. Publishing cleared the ID, and the next critical created a new one. SQLite faithfully persisted that decision.

Consider two executions that deliver identical bytes. A node signs the last normal proof and stays up, or signs it and resets before it reaches the receiver. Until evidence of the new generation arrives, the receiver cannot distinguish the two. The observations concern four distinct times.

| Time | What is established |
|---|---|
| Measurement | Physical acquisition occurred earlier. The device may reuse its latest buffered sample within its own age policy. |
| Signing | An enrolled, correctly functioning node accepted the challenge for its then-current sample. This relies on key custody, firmware and counter integrity. |
| Receipt | A matching response is locally timely for up to 1 s from challenge issuance. A superseding observation known to the receiver changes the decision. An unknown one cannot. |
| Decision or SQLite commit | More time can elapse. Persistence makes a decision durable. It adds no observation of the device. |

The [Phase 3 experiment](../release_phase3/SECURITY_VALIDATION.md) found 1,427 supersessions hidden at receipt in 30,000 trials, including 863 resets and 564 sample replacements. [Repeated packet checks](results/operators.json) reproduced these counts. A different sampling design targets the precise recovery boundaries below. Its frequencies are conditional on deliberately induced races.

## Receiver contract

1. Open or hold the rule incident and retain its maximum severity. Critical observations awaiting proof remain evidence even when they cannot establish a live alarm. Known invalidity, loss, supersession, unresolved critical evidence or a new boot cannot serve as a clean continuation.
2. In the minimal witness, q1 is critical and q2 through q5 qualify as clean. At q5 [Recovery](../../src/detection_engine/recovery.py) saves a candidate. The peak and ID remain active. Health reports recovering.
3. Require another healthy, eligible, unheld, contiguous exchange in the same generation. Its challenge must **start strictly later than candidate receipt plus 1 s**. An equally timed or faster proof cannot close. The first such witness, usually q6 at the nominal cadence, closes the history and installs an identity guard. This tests the next sequence and elapsed challenge interval. It does not prove a new measurement was taken after candidate receipt.
4. While guarded, a verified non-clean sample including a restart resumes the previous ID at least at its previous peak. The transition is `escalate` with `INCIDENT_CONTINUED`, including when the peak itself is unchanged. A further eligible clean witness requested strictly beyond the close window retires the guard, usually q7. A subsequent hazard then opens independently.
5. An interrupted active run needs fresh qualification. An owner restart restores a committed candidate as `requalifying` and requires the full clean run again. A committed guard retains its ID and peak. Pending challenges cannot be carried over. A review can resolve a specific evidence hold only. It cannot force a clean run, retire a link or manufacture a proof.

Review `health().freshness` per room, including `proof_scope`, `recovery`, `provisional_at`, `guarded_incident`, `guarded_peak`, `reference`, `sensor_faults` and unresolved count. Check `guarded` and `coverage_degraded` even when `active` is zero. Use independent site assessment during a hold. Once valid evidence, time, reference compatibility and coverage return, observe a fresh run and both witness boundaries. FG3 stays local. The v2 dashboard cannot monitor this recovery state.

## Attempts to falsify the fix

![Hidden timing outcomes](figures/timing.svg)

[Two seeds](results/incident.json), 410401 and 410402, vary signing, reset and arrival offsets. The next critical verified in every trial. Visible and late columns are mutually exclusive by construction.

| Decision tested | Trials | Supersession seen | Hidden but expired | Hidden and timely | Result on timely hidden proof |
|---|---:|---:|---:|---:|---|
| q5 candidate | 100,000 | 14,286 | 4,959 | 80,755 | 0 closes, 0 new IDs |
| q6 corroboration | 10,000 | 1,428 | 502 | 8,070 | 8,070 historical closes, 0 new IDs |
| q7 retirement | 10,000 | 1,429 | 506 | 8,065 | 8,065 retirements followed by new IDs |

Seed 410401 reproduces q5 at index 1 with signing, reset and receipt at +354, +512 and +677 ms. At index 50000 q6 signs at +307 ms, resets at +678 ms and arrives at +847 ms. The incident closes despite the unseen reset, then resumes under the same ID. At index 50003 q7 signs at +94 ms, resets at +463 ms and arrives at +881 ms. The ID is retired before the new critical reaches the gateway. Both later counterexamples are release limitations. Adding a finite number of further witnesses moves the final ambiguity.

[State enumeration](results/incident_states/state.json) found 0 disagreements in 299,592 prefixes. It models receiver knowledge. The [migration and cut results](results/recheck/migration_v5/persistence.json) cover durable candidate and guard boundaries. The [fault grid](results/sensors.json) also demonstrates an apparently plausible frozen sensor before its diagnostic threshold. These tests cannot establish continuous physical safety. If operational policy requires identity across arbitrary unseen resets, require an external site decision before final closure, with a separate approved audit and control design.
