# FireGuard | Restart Phase 2 controller handover

**17 December 2026 · CONDITIONAL PASS for offline release-candidate review. Keep operational deployment on hold.**

[Acceptance assessment](ACCEPTANCE.md) · [Design alternatives](DESIGN.md) · [Protocol and evidence states](PROTOCOL.md) · [Implementation, migration and rollback](IMPLEMENTATION.md) · [Regression](REGRESSION.md) · [Risk register](RISK_REGISTER.md) · [Reproduction](README.md) · [Changed files](INVENTORY.md)

## Executive summary

The working firmware and local receiver now implement FG3. Every eligible observation carries a persistent boot generation, a per-generation sequence, a random boot discriminator and an authenticated body. The receiver challenges the node **after receiving the observation**. Only a matching timely reply for the node's latest sample can enter the rule engine. Potentially critical evidence is signaled and written to a separate local journal before the challenge leaves the host.

The candidate recovered the first delivered critical reading in **130/130 original cases** and **130/130 first-packet-loss cases** under a responding node. All 480 original randomized histories ran through the new operational Python path and disposable SQLite stores. None of the 144 earlier-boot arrivals that advanced the Phase 1 prototype became verified current readings. All 19 critical observations among them retained an evidence path.

The protocol cannot establish that the node is still running at the instant a reply reaches the host. A valid responder can reset immediately after signing. Likewise, a lost reply leaves an unconfirmed advisory, even if the hazard is genuine. Those limitations, the unresolved-review workflow, board qualification and trust provisioning remain release blockers.

## Root cause and correction

The original RoomNode restarted a RAM sequence at one. It consumed positions even when transmission failed. The old Gateway omitted boot identity and uptime from serial DATA. The detection tracker used source and room, checked its seen window and known holes before a sequence-1 restart heuristic, and ignored backward values before fusion. Its 64 previous positions plus the head could contain 1 through 65. The durable checkpoint faithfully restored that ambiguous history. At head 65 the next allowed sample could arrive 130 seconds after the first new one. Losing frame 1 also defeated the only low-counter restart signal.

The new host compares authenticated generations and sequence within a pinned assignment. It keeps the high-water mark, room state and incident lineage in one commit. It invalidates pending challenges on disconnect or host restart. An authenticated reset changes the affected room's learning window and streaks while preserving its active ID and peak. Invalid sibling quality remains visible. Existing rule thresholds retain authority and ML stays advisory. The independent pre-confirmation evidence screen uses the same critical rule logic without training or updating live state.

A boot announcement can be lost. An ordered counter cannot establish freshness when the next generation has yet to arrive. A per-session grant leaves the same problem inside a session. The selected per-observation exchange costs extra traffic and one round trip. It removes reliance on packet 1 and synchronized device clocks. [Architecture decision and rejected options](DESIGN.md)

## Before and after

| Synthetic result | Original | Phase 1 ordered prototype | FG3 |
|---|---:|---:|---:|
| Whole bursts missed, 130 positions | 56 | 0 | 0 |
| Whole bursts missed when packet 1 was lost | 121 | 0 | 0 |
| First available coordinate admitted, observable grid | 7,068 / 32,085 | 32,085 / 32,085 | 32,085 / 32,085 |
| Prior-boot readings admitted on original randomized schedules | 811 | 144 | 0 at proof time |
| Advancing, current-generation critical arrivals evaluated | 4,136 | 15,234 | 15,012 |

[Reproduced baseline](results/reproduced/sweep.json) · [Phase 1 properties](results/reproduced/properties.json) · [FG3 sweep](results/final/scenarios.json) · [Bounded grid](results/bounds.json) · [SQLite replay](results/proof_replay/replay.json)

![Whole bursts missed before and after correction](results/bursts.svg)

The original signals include 20 seconds of silence ticks, then a ten-reading 66 °C burst at two-second cadence and unavailable gas. Arrival of sequence 2 already costs an interval when 1 is lost. The 20 ms response delay is simulated. The host benchmark separately measures processing. The 50,715-case grid is a transport experiment. In 18,630 combinations the entire burst was lost before arrival.

![Earlier-boot suppression and current-generation tradeoff](results/freshness.svg)

**The tradeoff is measurable.** Of the 15,234 advancing current-generation critical arrivals, 222 had been superseded by another acquisition at the node. FG3 preserved those measurements as evidence without confirming them as latest. This can reduce confirmed sensitivity to short events. The [independent reconstruction](results/independent.json) predicted 15,012 still-latest critical readings. The real Python and SQLite path produced that count. Across all 21,721 delivered critical occurrences, including repeats and delayed observations, the journal retained 18,300 distinct bodies and every occurrence. There were 250 unresolved bodies after 480 reopens. They require review. These counts describe readings, not fires or distinct missed incidents.

## Validation beyond the original study

- **Randomized stress.** [3,600 seeded schedules](results/final/transport.json) produced 1,052,784 arrivals, 152,730 lost data samples, 168,714 extra sends, 88,009 generations, 11,779 corrupted tags and 124,127 prior-proof attempts. With additional challenge and response loss, 608,994 samples were confirmed, including 93,362 critical. All 161,337 readable critical arrivals returned evidence for handling at the gate. This million-arrival arm did not perform a million SQLite commits.
- **Ordering and state.** [Exhaustive checks](results/bounds.json) found zero differences across 3,188,646 bounded ordering decisions and 299,592 state-machine prefixes. All 1,216 single-bit mutations failed authentication or parsing and 316 serial split/disconnect positions recovered as specified. Tests covered 734 timer wraps at sparse boundaries across 100 simulated years. A separate three-hour dense run exercised local backlog and detector parity.
- **Freshness.** The simulator knew of 141,070 earlier-boot data arrivals in the large arm. The receiver explicitly recognized 124,133 as retired. The rest could include untrusted or ambiguous traffic. No already-retired sample was confirmed under the latest-only node model. [Historical reply injection](results/proof_replay/replay.json) rejected 1,824 correctly signed answers for different exchanges. The [post-response race](results/bounds.json) demonstrates the remaining information limit.
- **Incidents.** Three active warnings escalated once each, held their identities over 256 synchronized resets and 63 receiver reopens, then closed only after eligible recovery. A separate constant-sensor control held all three. With every proof unavailable, all ten critical arrivals were journaled, zero were confirmed and a later active incident could not automatically clear over the unresolved entries.
- **Recovery.** [Five controlled exits](results/final/crashes.json) recovered exact pending prefixes of five or nine entries. After explicit replay where needed, all cases held nine unique rows. An exit inside the first evidence transaction left no durable new observation. A pre-proof or mid-proof exit after the first commit preserved the unresolved critical evidence. Neither pending challenges nor old grants are resurrected. Abstract generation-reservation trials cannot establish physical NVS durability.
- **Regression and cost.** All 496 distinct tests passed. Both firmware builds and C++ checks passed. The 16,200 paired hybrid decisions matched. P99 host processing rose from 2.365 to 3.522 ms. P99 critical evidence intake was 1.671 ms with logging output suppressed. The network exchange is extra. [Detailed execution report and failed attempts](REGRESSION.md)

## Operational handoff

No in-place migration is approved. The receiver uses a separately versioned, bound v3 database. A prior sequence cannot establish an authenticated floor. Freeze and reconcile existing incidents, evidence, receipts, pending work and ledger before considering new enrollment. Require compatible receivers first and a separately authorized device trust process. Preserve both histories after any cutover. A previous binary must never ingest v3 or roll back a trusted floor. [Migration and rollback procedure](IMPLEMENTATION.md)

FG3 requires explicit enrollment for physical serial capture. An old DATA frame can supply an advisory but cannot become a verified current decision. Historical replay and synthetic legacy fixtures continue through the old path. The legacy recorder and remote delivery/status workers are disabled on FG3. No new automated controls or cloud integration are introduced.

**Release blockers.** Authorize only further controlled review until the [hardware and safety requirements](RISK_REGISTER.md) are resolved. They include verified power-cut behavior and enrollment, independent rollback protection, physical latency and sensor tests, recovery from unavailable evidence, bounded storage, review disposition and approval of freshness semantics. The synthetic evidence does not establish physical fire detection performance.

**Integrity.** Branch `main` remains at `ad3e38d1271edcb1948c21ce05b73db69f27c48d` with uncommitted candidate work. All 45 prior files match the [entry manifest](baseline.sha256). The approved model was read and verified. Model bytes and operational thresholds are unchanged. There was no access to private operational databases, live credentials, IAM, the live Firebase project or physical devices. Firebase tests used local emulators and disposable identities. No flashing, billing changes, commits or pushes occurred.
