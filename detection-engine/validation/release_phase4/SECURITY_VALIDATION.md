# Defensive validation and trust boundaries

The tests used built-in synthetic identities, local files and emulators. They exercised protocol correctness and fail-closed behavior. No live credentials were used or created. Treat the following as software evidence under the stated assumptions.

| Boundary | Check and result | Residual exposure |
|---|---|---|
| Framing and enrollment | [Bounded checks](results/history/bounds.json) covered 1,216 single-bit faults and 316 stream split or disconnect cases. Room-specific keys must be distinct. [Packet checks](results/operators.json) recorded 14,777 bad frames and 13,170 cross-room refusals. | Physical ownership, secure storage and enrollment remain unverified. A trusted but faulty sensor can sign plausible bad data. |
| Freshness, reordering and reuse | Single outstanding challenge per room, session, counter and random contribution. 8,192 distinct challenges under repeated random input, 8,191 old proof refusals and one exhaustion stop. 0 retired verifications in the [transport run](results/history/transport.json) for compliant signers. | A timely proof describes signing. See [counterexamples](INCIDENT_INTEGRITY.md). An unauthenticated disturbance can reduce availability. |
| Generation and rollover | Strict in-generation increase, conflicts on contradictory boot or content, no modular rewind. 65,536 modeled storage paths and 524,288 attempts had no simulated reuse. Sparse timer and rotation coverage included 734 wraps. | Restoring all trusted state to an earlier valid snapshot can evade local checks. Validate real NVS and rollback protection independently. |
| Legacy and ambiguity | Legacy DATA does not feed verified rule state. Known-room critical legacy or unverified observations can remain advisory evidence. Supersession, storage fault and backward time inhibit recovery. | Ineligible unresolved evidence can demand independent service indefinitely. No automatic waiver. |
| SQLite | v5 binds recovery to context, room checksum and verified cursor. Each evidence revision is keyed. A separate domain binds the recorded count and review head including session. The audit uses the first sorted enrollment key. On reopen missing or inconsistent required records fail closed. Damaged references quarantine learning in the affected room. | Keys, host process, directory and clock require trust. This is neither protection against a compromised owner nor an external monotonic audit anchor. No proof of whole-store anti-rollback. |
| Reporting | Dashboard tests cover status age, conflicting equal times and caution. The local receiver exposes guarded IDs, peak and coverage. Functional Sender/Reporter separation remains, subject to [IAM limitations](FIREBASE_READINESS.md). | Real effective permissions, browser clients and FG3 remote delivery remain unverified. |

## Review authorization and interruption

[Review logic](../../src/detection_engine/review.py) authenticates the exact context, actor, action, reason, revision and request. A matching replay receives the original receipt. A conflicting request is rejected. Reconciliation needs an earlier acknowledgement by a different actor, an eligible cause, a later verified witness and no outstanding proof for that room. It changes the evidence hold only. Signatures cannot prove a physical inspection actually occurred.

[Five-action enumeration](results/operators.json) covered 3,125 paths, 15,625 prefix checks and 3,125 reopens. There were 2,535 accepted or repeated requests and 3,715 refusals. No disposition disagreed with the oracle. The flood exercise retained 4,097 cards across 82 pages and reopen, rejected a second owner and exercised an aborted write. At two review transaction cuts, before-commit needed replay and after-commit did not. Each retry converged to two journal actions, zero unresolved for the reviewed item and **one still-active incident**.

The [focused tests](../../tests/test_phase4_incident.py) also cover a recomputed plain checksum, removed holds or guards and policy mismatch. Existing [reconciliation constraints](../release_phase3/RECONCILIATION.md) remain relevant. Do not infer that a signed review means clearance or that every unverified cause is eligible.

## Information handling

Only repository source preimages, public test fixtures, digest pins and aggregate outputs are included. No local registration, operational checkpoint, raw operator records, private credential file or real SDK transcript belongs in the package. Public client configuration is separate from IAM authorization. Evidence hashes detect drift relative to a trusted copy. Store the release manifest independently before distribution.
