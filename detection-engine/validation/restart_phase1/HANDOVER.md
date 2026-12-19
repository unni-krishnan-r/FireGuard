# FireGuard | RoomNode restart investigation

**Controller handover · Advanced Corrective Engineering Phase 1 · 17 December 2026**

Study baseline `ad3e38d1271edcb1948c21ce05b73db69f27c48d` · Offline synthetic validation · **Operational defect remains open**

[Design, alternatives, migration and release gates](DESIGN.md) · [Reproduction and evidence map](README.md) · [Machine-readable results](results/) · [Preservation manifest](baseline.sha256)

## Decision for the controller

**Prioritize a versioned, durable generation per enrolled RoomNode and a sequence within that generation.** Keep the room's active incident through a verified restart. Require evidence of freshness whenever identity is uncertain and preserve unconfirmed critical observations separately. Approve a receiver-first implementation only after resolving those semantics. This is a design recommendation. No operational repair or deployment has occurred.

The current engine silently suppressed all ten critical readings at **56 of 130** restart positions. Losing only the first post-boot frame raised the number of complete misses to **121 of 130**, even though nine critical readings still arrived. The ordered prototype evaluated the first available critical reading at **130 of 130** positions in each experiment.

**Ordering alone leaves a second hazard.** In a separate randomized test the ordered prototype accepted 144 readings, including 19 critical ones, from a boot that had already ended. The receiver had yet to observe its successor. An ideal confirmed session excluded those readings using information unavailable to the current system. Waiting for confirmation can also hide a short incident. Release remains blocked on freshness, preservation of late and conflicting evidence, durable identity recovery and safe behavior while trust is unresolved.

## Root cause and exact failure boundary

A node reuses a counter after losing RAM. The wire carries no boot identity through to the host. The receiver uses a per-source, per-room high-water mark and bounded history spanning boots. It tests for duplicates and known gaps **before** considering a restart. A valid new measurement can therefore take the same path as an old retransmission and never reach detection.

Let `h` be the last accepted sequence and `q` the received sequence. For a contiguous history starting at 1, no natural wrap and ordinary small heads, the tracker remembers the head and the prior 64 positions. The following cases follow directly from [Tracker.observe](../../src/detection_engine/continuity.py#L24).

- At `h = 1…65` the value 1 is still in the seen set. A fresh 1 is a duplicate. The same holds for the remainder of the repeated prefix. The first new accepted value is `h + 1`. At head 65, 65 ignored samples add 130 seconds from the first post-boot arrival to the next admitted sample at the nominal cadence. That sample is already outside the ten-reading critical burst.
- At `h = 66…130`, 1 has aged out. With `delta = (q − h) mod 2^32`, only `q = 1`, `h > 1` and `delta ≥ 2^31` trigger the restart branch after the earlier checks. A late old 1 can take this same branch. A remembered hole can consume the reading as a late fill first.
- If frame 1 never arrives, the restart branch cannot run. Other unseen backward values are out of order even outside the recent set. A contiguous restart at 2 can remain suppressed until the old head is passed. **The 64-position window does not bound this outage.** The half-range and wrap cases require separate treatment.
- Invalid records have a different forward-only check against the accepted head. A usable sibling can still supply critical evidence when allowed through. An invalid record does not advance the accepted tracker. A design must distinguish the received coordinate from the last valid measurement.

The [ambiguity experiment](results/comparison.json) supplied identical serial bytes, source, history and arrival time for a genuine reset and a delayed retransmission. The current engine rejected both at gaps of 2, 6, 14, 22 and 600 seconds. A 14-second shortcut would accept both at the last three gaps. No deterministic rule operating only on those identical observations can reliably choose opposite outcomes. Reordering two tracker branches, clearing the tracker on silence or shrinking the window would leave this ambiguity.

## Trace from acquisition to recovery

| Stage and source at the study revision | Behavior that matters |
|---|---|
| [RoomNode sketch](../../../firmware/Room1/Room1.ino#L116) | A RAM uint32 starts at zero. Sampling increments it before reading sensors on the 2,000 ms schedule. DHT failures can yield missing values. MQ-2 reports −1 during the 600,000 ms warm-up. The sketch records millisecond uptime, prints locally and submits only if the radio is ready. A skipped or failed send consumes its number. There is no application backlog to guarantee delivery of 1. |
| [Shared ABI and registration](../../../firmware/libraries/FireGuardCommon/src/FireGuardCommon.h) and [MainUnit](../../../firmware/MainUnit/MainUnit.ino) | A native 40-byte frame carries room, sequence, temperature, humidity, gas, flame and uptime. The Gateway checks exact size and registered sender/room, then tries a nonblocking enqueue into 20 slots. Overflow drops the frame and updates a counter. Address matching has limited trust value. The sketch sets peer encryption off. Serial `DATA,room,seq,temp,hum,gas,flame` omits uptime and sender address. Neither format supplies a boot identity. |
| [Framer and decoder](../../src/detection_engine/stream.py), [contract](../../src/detection_engine/contract.py#L81), [serial input](../../src/detection_engine/runtime.py#L109) | Framing, parsing and sensor validation precede admission. The serial path timestamps with host elapsed time and handles partial lines and disconnects. Silence ticks advance health independently. Arrival time cannot establish where a delayed packet was acquired. |
| [Gateway capture](../../src/detection_engine/gateway.py#L287), [binding](../../src/detection_engine/binding.py#L19) and [Runtime](../../src/detection_engine/runtime.py#L311) | Registration ties the stream to a Gateway and declared rooms. The site, demo, acquisition and node assignments scope continuity. Reconnecting the transport can preserve the source and elapsed-time origin. These identities provide no per-boot ordering. |
| [Monitor](../../src/detection_engine/monitor.py#L148) and [tracker](../../src/detection_engine/continuity.py#L24) | Per-room time checks precede the invalid or regular path. A stale/offline tick breaks measurement and recovery streaks while retaining history and any active incident. Duplicate, out-of-order and late-fill outcomes return no snapshot. Runtime increments `ignored_temporal` and skips advice, event creation and the sample commit. The root failure precedes all thresholds and ML. |
| [Rule decisions](../../src/detection_engine/monitor.py#L62), [reference](../../src/detection_engine/baseline.py) and [advice](../../src/detection_engine/advisory.py) | A recognized restart breaks the feature run and resets the reference. Gap or silence alone breaks the run. A valid critical override can act immediately. Active peak and incident lineage survive interruptions. Only eligible evidence supports recovery. ML advice cannot recover an input that never reached this stage. |
| [Recording and replay](../../src/detection_engine/recording.py#L66) | Recording quality has its own tracker. Replay must carry the same format, binding and epoch if transport behavior is to be reproduced. Updating the live monitor alone would leave discrepancies. |
| [Events and SQLite](../../src/detection_engine/delivery.py#L79), [restore](../../src/detection_engine/delivery.py#L238), [commit](../../src/detection_engine/delivery.py#L282) and [v2 outbox](../../src/detection_engine/outbox_v2.py) | Telemetry keys include the source/room, elapsed time and sequence. Transition events use a transition ID. A transaction stages messages with room clock, last contact, health, severity, incident and tracker head/seen/holes. Restore preserves the ambiguous head and active state. Learned samples are absent, so inactive state resumes unknown. A process restart with the checkpoint can reproduce the defect. |

The [existing contract](../../docs/contract.md) acknowledges sequence ambiguity. The [monitor restart test](../../tests/test_monitor.py#L71) starts above the overlapping prefix, and the [Day 3 identity tests](../../tests/test_day3_identity.py#L139) exercise proposed identity behavior. Neither provides a boot identifier on the present wire.

## Controlled reproductions

The unchanged [D04 sweep](../d04/restart.py) was run into a fresh destination. All non-environment fields matched the prior result, including SQLite reopens at heads 9, 10, 64, 65 and 66. An independent driver replayed all 130 positions through the real engine with each policy. Each prefix ran at 2 s cadence. Ten silent ticks took the room offline. Post-boot frames 1 through 10 carried 66 °C with gas unavailable. Frame 1 would arrive 22 s after the previous sample. The loss variant begins at frame 2.

| Engine policy | First frame | Critical on first delivery | Later in burst | Entire burst missed |
|---|---|---:|---:|---:|
| Existing | Present | 65 | 9 | 56 |
| Existing | Lost | 1 | 8 | 121 |
| Ordered generation | Present | 130 | 0 | 0 |
| Ordered generation | Lost | 130 | 0 | 0 |
| Already-confirmed lease | Present | 130 | 0 | 0 |
| Already-confirmed lease | Lost | 130 | 0 | 0 |

The first-loss case adds one transmission interval before first delivery. The current complete misses cover heads 10–65 with the first frame present and 10–130 with it missing. All five ordered SQLite reopen checks admitted frame 1 immediately. The lease trials assume a valid grant in advance. [Original rerun](results/restart.json) · [Comparisons and grid](results/sweep.json)

![First delivery, delayed response and missed bursts by policy](results/burst.svg)

**Expanded transport grid.** Across 1,035 prior heads including half-range and rollover boundaries, seven loss prefixes and seven burst lengths, 50,715 combinations were evaluated. In 18,630 cases the entire critical prefix was lost in transport. No receiver could detect that burst from these inputs. Of the remaining **32,085** combinations, the current tracker delayed or missed 25,017 and missed 23,684 completely. Both candidate gates admitted the first available critical coordinate in all 32,085. This grid tests transport decisions with nested prefixes. Only the smaller engine experiments establish actual severity outcomes.

## Generative, exhaustive and adversarial evidence

[Seeded tests](results/properties.json) used three workers, 480 fixed seeds, 96 ticks per room and three rooms. Across 138,240 scheduled samples and 11,818 node generations, 20,269 samples were lost and 22,575 extra sends were introduced. The resulting **140,546 arrivals** included consecutive and simultaneous resets, delay, duplication, missing and invalid channels, and a forced outage. Test-only hidden acquisition ordinals supplied the independent ordering oracle.

| Property | Demonstrated result |
|---|---|
| Strictly advancing order | 98,327 arrivals advanced the observed acquisition order. The ordered policy rejected all 42,219 nonadvancing arrivals. The existing policy admitted 990 nonadvancing arrivals. |
| Current critical evidence | All 15,234 current, advancing critical arrivals produced CRITICAL snapshots in both candidate arms. The existing arm ignored 11,098, including 796 while it had no active incident. Counts are readings. Multiple readings may belong to one incident. |
| Prior-boot arrivals | The current policy admitted 811. The ordered policy admitted 144 before the newer generation was seen, including 19 critical readings. These categories can overlap other counts. The ideal lease admitted zero because the simulator notified it immediately on every boot. |
| Room isolation | Every ordered arrival checked the other rooms' cursors. All 10,494 candidate transition attribution checks matched the input room. No oracle assertion failed in either candidate against its respective specification. |
| Exhaustive short streams | All 15,625 length-six streams over five ordered identities gave 93,750 decisions. Existing admission differed from the maximum-ordinal rule 27,014 times. Ordered admission matched throughout. This is exhaustive only over that alphabet and length. |

![Prior-boot acceptance and independent handshake-loss model](results/tradeoffs.svg)

The [handshake model](results/comparison.json) allows a two-leg exchange per sample without buffering. Among 10,000 synthetic ten-sample bursts per loss setting, independent per-leg loss of 0%, 10%, 30%, 50% and 80% produced 0, 0, 14, 526 and 6,635 complete misses respectively. The analytic probability under this model is `(1 − (1 − loss)²)¹⁰`. A fixed wait of ten or fifteen samples also hid the entire burst. These tests challenge assumptions. They do not estimate physical link quality or field reliability.

## Failure modes and implications

The following evidence comes from [boundary and detector probes](results/adversarial.json), [link tests](results/link.json), [comparison](results/comparison.json) and [recovery tests](results/recovery.json). Proposed safeguards require separate implementation.

| Condition | Observed outcome or explicit limitation | Required treatment |
|---|---|---|
| Gateway disconnect, truncated input and reconnect | The real serial loop with memory-only bytes processed 20 nominal and 10 critical readings on Gateway-only reconnect. Joint node reset left 20 processed, 10 ignored and no incident. The candidate codec passed 126 split points and 126 truncated reconnects, accepted three room-critical readings and rejected all three duplicates. | Preserve order through reconnect. Discard incomplete lines. Re-establish uncertain trust per node. This models the interface, without testing physical Gateway power loss. |
| Delayed data and retransmission | A late sequence 1 after head 80 was taken as a restart and opened CRITICAL. After learning a newer epoch the ordered gate rejected retired traffic. Even that gate missed a lone critical 1 delivered after normal 2 in the same epoch. | Keep live state monotonic. Retain, identify and surface late critical evidence separately. Do not use it to clear or backdate current state. |
| Invalid and conflicting data | An invalid humidity field with usable critical temperature still produced CRITICAL on restart. All channels absent yielded DEGRADED/UNKNOWN without an incident and held an active peak. Equal or reversed time was rejected. A corrected critical body at an already used coordinate was silently suppressed by the lab gate. | Commit a separate receive cursor, retain an immutable body fingerprint and provide explicit conflict and quality reporting. |
| Sequence or timer wrap | The current receiver accepted `2^32−2, 2^32−1, 0, 1`. A true reset from the maximum to 1 looked like a rollover gap and omitted the restart-specific reference reset. The candidate rotated generations before zero, rejected zero and tolerated uptime wrap. | Encode rotation reason. Refuse generation exhaustion and reconcile trust. A planned rotation may warrant different learning behavior. |
| Durable generation allocation | All 6,561 modeled eight-cut patterns made 17,496 confirmed first transmissions without reuse under an atomic old-or-new word assumption. Reusing an epoch with a higher sequence still looks valid. | Verify durable reservation before use and protect the enrolled floor against rollback. Actual ESP32 storage and brownouts remain untested. |
| Legacy coexistence and integrity | The legacy decoder accepted DATA and rejected DATA2. The test codec refused 60 radio and 17 serial negative cases. A syntactically valid changed temperature passed. Independent trials with different bodies but reused elapsed time and sequence produced equal old telemetry keys. | Pin supported versions per registration. Require provenance and versioned identity. Key equality here demonstrates an ambiguity under coordinate reuse, with no evidence of live receiver data loss. |
| Untrusted future generation | **Inferred risk.** A falsely high generation could advance the gate and suppress subsequent genuine lower generations. | Establish authenticity and verify enrollment or recovery authority before committing a new floor. A numeric maximum alone cannot establish trust. |

### Learned references, incident continuity and control

- **Normal restart.** With nominal data and gas first available at sample 300, the ordered trial opened no incident and first returned NORMAL at sample 316, or 632 s after boot. The 16 eligible reference observations precede the next evaluation. This interval depends on the test cadence, availability and eligibility.
- **Weaker evidence.** After 30 reference samples, the same five observations at 33 °C and gas ADC 570 ended in WARNING with continuity and UNKNOWN after a verified reset, even with gas immediately available. The immediate critical test success cannot be extended to reference-dependent detection. Retaining stale learning also carries risk. Keep the limitation visible and separately validate any restoration policy.
- **During an incident.** Three rooms opened independent WARNING incidents. The first of twelve consecutive simultaneous resets escalated all three to CRITICAL. Subsequent resets, loss of contact, retired packets and missing gas preserved each ID and peak. Four eligible recovery samples at positions 300–303 closed each once at 606 s on the last boot. There were three opens, three escalations, three closes and zero model fallbacks. Closure and return to learned NORMAL are separate outcomes.
- **Unchanged streams.** In the no-reboot hybrid comparison, 4,320 snapshot/advice pairs and 180 silence ticks matched exactly. Median host call times were 183.0 µs existing and 179.9 µs ordered. The corresponding 99th percentiles were 681.0 and 724.8 µs. This single run supplies neither a performance guarantee nor embedded timing.
- **Automated safety control.** No end-to-end actuator command and feedback path was identified in the tracked project. A missed opening could withhold a future response. A stale opening or duplicate command could prompt inappropriate action. These are hypothetical hazards. Keep command authorization separate from detection. Uncertain freshness cannot authorize an action or clear an active incident. Require a separate equipment-specific review. No automation was tested or approved.

### Engine restart, SQLite and delivery

The isolated subclass adds a room-specific generation and received sequence to the existing transaction. All paths used disposable synthetic databases with SQLite 3.50.4. A controlled child process exited at each cut. The durable mock receipt simulated persistence before acknowledgment.

| Failure cut | Pending rows before cut | Rows on reopen | Distinct mock effects after recovery | Rows left |
|---|---:|---:|---:|---:|
| Inside the write transaction | 35 | 35 | 39 | 0 |
| Commit complete, before promotion | 35 | 39 | 39 | 0 |
| Mock receipt saved, ACK absent | 35 | 39 | 39 | 0 |

The first case required **explicit replay of the uncommitted input**. SQLite cannot reconstruct an input never durably captured. The four new documents represented telemetry, health, severity and incident. Existing IDs and pending checksums survived the tested cuts. These are process crashes with idempotent mock handling. They establish neither radio replay capability nor exactly-once physical effects.

Across 144 commits and 47 reopens the lab retained three active IDs and rejected 141 replays. Missing or corrupted experimental identity state, a changed binding and an older reader were refused. Maximum uint64 generation round-tripped. An invalid reading's receive coordinate survived restart. In a separate lost-ACK and interrupted delivery trial, all 108 local decisions matched the control with delivery disabled. Two pending and 130 deferred rows drained to 132 distinct mock receipts after reopening, with no residual rows. Whole-file rollback, real power failure and migration of historical records remain unverified.

## Authorization boundary

**Demonstrated** findings apply to the pinned code, synthetic schedules, actual Python execution and disposable SQLite stores described here. The [87 selected pre-existing tests](results/controls.json) passed with zero skipped. The full 478-test suite was not rerun. All 22 prior validation files are preserved by SHA-256. The lab package is confined to `detection-engine/validation/restart_phase1/`. No tracked source, settings, firmware, learned model or private database was changed. No live service, credential creation, billing, hardware, commit or push was involved.

**Conditional or unverified** items include durable board allocation, flash wear and latency, authenticated generation provenance, true instantaneous reboot notification, real RF/serial behavior, migration and rollback in a deployed fleet, late-evidence handling, actuator safety and field detection rates. The preconfirmed lease is an upper bound under privileged knowledge. The ordered gate is a research prototype with known counterexamples.

The [ranked design and file-by-file plan](DESIGN.md) specifies migration, rollback and measurable gates. The first controller decision is whether to authorize work on the versioned contract, trust and evidence semantics, and failing regression fixtures. **Stop here pending controller authorization.**
