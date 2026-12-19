# Residual risk and rollback

Rank reflects engineering priority, without a field probability estimate. The [acceptance gates](ACCEPTANCE.md) govern release.

| Rank | Exposure and demonstrated status | Owner and required next evidence |
|---|---|---|
| 1 · Critical | A valid reply may predate an unseen reset or new measurement. Confirmed incident split at the fourth recovery sample. | Safety controller must choose latched clearance or an independent interlock and define response-time semantics. Prototype against [the witness](boundary.py) before accepting physical closure. Never infer a physical all-clear. |
| 2 · High | Receiver or RoomNode restart suppresses a learned warning in the controlled suffix. | Detection lead to evaluate time-bounded reference restoration with authenticated sensor continuity, quarantine and poisoning tests. Require calibration and comparative sensitivity evidence before changing policy. |
| 3 · High | NVS corruption, coherent rollback, cloned room keys, host compromise or copied reviewer authority. Key reuse can defeat identity binding. | Security and embedded leads to qualify protected enrollment, independent monotonic inventory, rotation, revocation, storage and bench fault handling. Do not simply reset the floor. |
| 4 · High | Pre-commit loss, overflow, unavailable sensors, unknown polarity, malicious advisory flood or disk exhaustion. Recovery can stall indefinitely. | Operations to define independent alert coverage, disk and queue limits, escalation times, manual inspections, offline retention and backup. Never clear by timeout. |
| 5 · High | Version 4 journal needs new trust configuration. No v3 migration. Original support note is external. Whole-store rollback can evade local checks. | Data custodian to design signed migration, independent audit anchoring and evidence retention. Two-person approval and protected backup before any cutover. |
| 6 · High | Development Reporter can have broad update scope. Effective IAM, deployment state and default database protection unverified. | Cloud owner to review inherited roles, accepted risk, backup and cleanup, then authorize each [commissioning stage](LIVE_COMMISSIONING_PLAN.md) separately. |
| 7 · High | Full telemetry overwhelms quota. Priority can still be delayed. Receiver poll rate, retries and multiple hosts can amplify backlog. | Transport lead to test transition-first sampling, shared budget and observed delivery capacity. Keep FG3 offline. |
| 8 · Medium | Browser time guards last only for the loaded page. Authenticated CLI exit assertion remains unexplained. | UI and cloud leads to qualify external time, restart behavior and an authorized read-only diagnostic. Treat uncertain commands as potentially committed. |

## Rollback boundary

No existing database was converted. An old binary cannot use the v4 store. Retain the complete Phase 2 working tree including untracked modules and tests separately from the Phase 3 candidate. HEAD alone predates those files. Use the [entry fingerprints](entry.sha256) to verify archived files. Hashes alone cannot restore source. Never hard-reset the shared checkout.

For an approved future cutover, first ensure independent hazard coverage, stop all owners and take an application-consistent SQLite backup including committed WAL state, linked evidence, immutable binding, enrollment backups under separate custody, and the independent project ledger. Verify integrity and restore in isolation. Record pending events, active incident IDs, verified floors and unresolved evidence before switching. Older readers must refuse v4 and v4 must refuse previous versions. No conversion by editing user_version. A fresh session cannot stand in for an active or unresolved old session.

On failure isolate the new owner and preserve its complete checkpoint, audit and logs. Resume a prior binary only with its own verified compatible copy after reconciling every newer incident, generation, outbox event and review. If monotonic continuity cannot be demonstrated, keep monitoring under independent supervision and stop the software cutover. Never rewind credentials, quota charges or generation to make a backup appear current. Firmware changes and rollback need their own board qualification and approval. The cloud procedure has separate stop and cleanup controls. No rollback or destructive migration was executed.
