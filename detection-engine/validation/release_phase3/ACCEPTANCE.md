# Release acceptance

**Decision rule.** PASS applies only to the tested scope. CONDITIONAL PASS allows review or preparation subject to named gates. FAIL blocks the stated use. A successful regression does not override a failed safety property.

| Criterion | Status | Decisive evidence |
|---|---|---|
| Entry baseline 496 before changes, expanded suite after | PASS | [496 then 525](REGRESSION.md), no final suite failures or reported skips, both targets compiled. |
| Historical evidence, ML and thresholds | PASS | [45 + 51 intact](results/audit.json), pinned forest digest, unchanged settings, monitor at Phase 3 entry, fusion and advisory files. |
| Original restart miss | PASS | [130/130 plus 130/130](results/history/scenarios.json) first delivered criticals confirmed under timely proof, including first-sample loss. |
| Authentication, duplicate, rollback and known stale input | PASS | Zero already-retired confirmations and order mismatches in [1,052,784 arrivals](results/history/transport.json). Counter exhaustion stops. Conditional on uncompromised enrollment, latest-only responder and independent storage. |
| No verified sample stale at receipt | **FAIL** | [1,427 hidden changes](results/security.json) among 30,000 stressed exchanges. Valid at reply is insufficient. |
| No silent loss after durable intake | PASS | [21,721 of 21,721](results/history/replay.json) critical occurrences. [250 retained](results/classify.json). RF loss, undecodable frames and cuts before first commit are outside that count. |
| Unconditional lossless intake | **FAIL** | [Pre-commit cut](results/history/crashes.json) requires replay. [Finite queues](results/audit.json) overflow under burst load. |
| No automated clearance from known ambiguity or review | PASS | [Three held IDs](results/reliability.json) with 504 missing critical proofs. Acknowledgement does not release. Two-person disposition emits no closure. |
| No unsafe incident split when actual state changes in transit | **FAIL** | [Hidden restart](results/boundary.json) permits closure and a new ID. Visible newer frame prevents closure. |
| No unauthorized operator reconciliation in tested threat model | PASS | 625 paths, 500 reopens, two forced exits, exclusive owner, negative signature, revision and support checks. Trusted host and enrollment are assumptions. |
| Preservation of learned sensitivity through restart | **FAIL** | [WARNING versus UNKNOWN](results/reliability.json) after either restart. No operational reference policy change. |
| Unknown polarity and sensor faults | CONDITIONAL PASS | Each retained active incident through 100 test readings. Indefinite hold needs a field procedure. |
| Quota and recovery | PASS | Mock reservations, contention, time faults, exact retry and blocked writes. No modeled day above 18,000. Host-local accounting only. |
| Full telemetry fits sustained write budget | **FAIL** | [788,545 outstanding](results/duration.json) after seven simulated days with daily outages. |
| Cloud authorization and hardware boundaries | PASS | Only synthetic SDK clients, blank-profile CLI version diagnostics, loopback emulators and offline compilers. No actual IAM, deployment, live commissioning, private operational checkpoint or physical access. This is a run record, without independent network capture. |
| Live permissions and actual FG3 hardware | CONDITIONAL PASS for planning only | Unverified effective IAM, index state, board durability, RF and physical safety. |

## Readiness

- **Offline release candidate — CONDITIONAL PASS.** Suitable for controlled offline review and further testing. Carry forward all failed properties and the schema boundary.
- **Live Firebase commissioning — CONDITIONAL PASS for a gated metadata-first exercise only.** Still unauthorized. Validate the independent approval record, ledger, identity, backups and isolated scope. Require fresh permission for a write probe. No FG3 export.
- **Physical deployment — FAIL.** Hidden-state incident split, reference sensitivity, unqualified hardware and absent independent clearance controls block use.
