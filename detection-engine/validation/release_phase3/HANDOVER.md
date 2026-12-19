# FireGuard Phase 3 controller handover

**17 December 2026 · Offline candidate review · No deployment authorization**

| Decision | Readiness | Scope |
|---|---|---|
| Offline release candidate | **CONDITIONAL PASS** | Continue isolated engineering and evidence review. Keep the failed safety criteria visible. |
| Live Firebase commissioning | **CONDITIONAL PASS** | Prepared for a separately authorized metadata check. Require a second approval for the isolated write probe. No FG3 export. |
| Physical deployment | **FAIL** | An unseen restart can split an incident. Hardware safety, persistence and RF behavior remain unqualified. |

## Decision-critical finding

The original sequence suppression did not recur. Both 130-position sweeps confirmed every first delivered critical with timely proof. The [new counterexample](results/boundary.json) demonstrates a different failure. A node signs its fourth clean recovery sample, then restarts before the gateway receives that valid reply. If the newer generation is still hidden, the incident closes and the next hot sample starts another ID. When the gateway sees the new boot first, it holds the original incident. The gateway cannot distinguish the hidden case from an uninterrupted node using the bytes received up to closure.

[30,000 synthetic timing trials](results/security.json) found 1,427 accepted replies superseded before receipt, including 863 hidden restarts. Those are stress-model counts. They are not estimates of field incidence. No accepted sample was already retired at signing under the responder assumptions. Do not use this proof as an independent physical all-clear.

## Completed work

1. **[Independent audit](IMPLEMENTATION_AUDIT.md).** Read the firmware, wire parser, gate, monitor, SQLite, delivery and dashboard paths. Enforced challenge separation across receiver opens and repeated draws, restricted heartbeat enrollment, retained the successful in-RAM generation floor, counted command queue drops, hardened cloud role checks and prevented clock rollback from reviving an expired report in a loaded page.
2. **[Critical evidence](RECONCILIATION.md).** Replayed 480 histories. All 21,721 critical arrivals were counted. All 250 previously ambiguous bodies remain unresolved, comprising 189 same-generation delays, 21 retired-generation arrivals and 40 beyond the trace. Only 209 had a later verified cursor. A new v4 local journal retains first cause and supports pinned signed acknowledgement and independent disposition. Review cannot close an incident or actuate anything. No existing store was migrated.
3. **[Security and faults](SECURITY_VALIDATION.md).** 1,052,784 transport arrivals, zero already-retired confirmations in that model, 1,824 historical replies rejected in SQLite replay, 20,000 mutated packets without false authentication, 625 review sequences and seven process-cut cases across the two harnesses. Pre-commit loss and finite queue overflow remain possible.
4. **[Reliability](LONG_DURATION_VALIDATION.md).** Seven simulated days produced 907,200 verified samples, 1,512 critical samples and 504 complete incidents in the good-channel arm. The interrupted SQL arm held three incidents with 504 unresolved critical bodies. Learned WARNING became UNKNOWN after restart. Full-rate export would leave 788,545 queued rows under the modeled budget. No sampling, threshold or model change was made.
5. **[Firebase readiness](FIREBASE_PREFLIGHT.md).** Mock SDK, local rules, quota, retry, browser and isolated identity checks passed. Eight version-only CLI exits were clean. Effective permissions and authenticated shutdown remain unverified. [Gated future procedure](LIVE_COMMISSIONING_PLAN.md) is prepared and unexecuted.
6. **[Hardware qualification](HARDWARE_ACCEPTANCE.md).** Fourteen proposed bench rows cover secure enrollment, power cuts, endurance, RF, timing, incident continuity, migration, rollback and isolation. No real device was used.
7. **[Regression](REGRESSION.md).** 496 baseline and 525 final tests passed. Both ESP32 targets built with the existing core touch warning. Dependency, TypeScript, Vite, rules and dashboard checks passed. All 45 original and 51 Phase 2 files matched their entry hashes. [Inventory](INVENTORY.md) separates 14 source, packaging and test paths from the new validation package.

## Next controller decisions

**First authorize an offline correction study** for the hidden-change witness. Choose a safe closure requirement, independent physical interlock or latched clearance, plus a learned-reference continuity policy. Require the counterexample and three-room hold tests in the next gate. Separately approve reviewer enrollment and support custody, v3 copy migration, queue and disk limits, sampling and operator procedures. No automated timeout dismissal is recommended.

Any live metadata access, any subsequent probe writes, cleanup, IAM or policy work, FG3 export, hardware enrollment, contact, power testing, flashing or physical operation requires separate explicit authority. Preserve independent safety coverage. No permission is implied by these results.

[Acceptance decisions](ACCEPTANCE.md) · [Ranked risks and rollback](RISK_REGISTER.md) · [Reproduction](README.md)

Work remains uncommitted at `ad3e38d1271edcb1948c21ce05b73db69f27c48d`. No live Firebase, user credentials, private operational database, physical hardware, billing, provisioning, package installation or upgrade, commit or push was used in this phase.
