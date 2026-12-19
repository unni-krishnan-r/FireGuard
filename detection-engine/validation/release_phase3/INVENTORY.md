# File inventory

Paths below are repository relative. This inventory separates the current changes from the earlier uncommitted candidate. [Entry fingerprints](entry.sha256) cover 125 selected files. [Audit output](results/audit.json) identifies 11 changed paths in that selection. The optional dependency declaration and two new files below complete the 14 code, test and packaging paths.

## Changes outside this validation package

| Path | Phase 3 change |
|---|---|
| `detection-engine/pyproject.toml` | Declare optional review support using the already locked cryptography version. No install. |
| `detection-engine/src/detection_engine/review.py` | New local signed journal, roster, action checks, effective holds and paging. |
| `detection-engine/src/detection_engine/proof.py` | Require enrollment objects and derive challenges with session and counter separation. |
| `detection-engine/src/detection_engine/proof_store.py` | v4 checkpoint, first disposition, roster pin, epoch and audit integrity. |
| `detection-engine/src/detection_engine/restart.py` | Review API, local health flag, persisted gate session. |
| `detection-engine/src/detection_engine/runtime.py` | Pass roster into FG3 store and restrict FG3 heartbeat registration. |
| `detection-engine/src/detection_engine/gateway.py` | Optional roster, existing-checkpoint offline review and receipt output. |
| `detection-engine/src/detection_engine/operational.py` | Explicit roles, target checks, cap, marker guard and operational status validation. |
| `detection-engine/tests/test_release_phase3.py` | New synthetic review, nonce collision, CLI and SDK authorization regressions. |
| `detection-engine/tests/dashboard_status.test.mjs` | Rollback and frozen clock regression. |
| `firmware/libraries/FireGuardCommon/src/RoomProof.h` | Retain last reserved generation in RAM and reject zero boot entropy output. |
| `firmware/Room1/Room1.ino` | Bounded proof queue overflow accounting and diagnostic. |
| `src/receipts.ts` | Page time guard for wall-clock rollback. |
| `src/Emulator.tsx` | Use guarded clock for the overview and freshness display. |

At entry `monitor.py`, `sources.py`, `firmware/MainUnit/MainUnit.ino`, `firmware/tests/host_checks.cpp`, `FireGuardProof.h` and `test_restart.py` already had work outside HEAD. Their entry hashes remain unchanged. Earlier changes in other files were preserved and extended where listed. Prior validation directories and the Day 4 report remain unchanged. No changes to the locked dependency file, model, settings, Firebase deployment configuration, rules or indexes. Git's tracked diff alone omits new files and includes earlier changes.

## New release_phase3 package

- [Handover](HANDOVER.md), [audit](IMPLEMENTATION_AUDIT.md), [review protocol](RECONCILIATION.md), [security](SECURITY_VALIDATION.md), [duration](LONG_DURATION_VALIDATION.md), [Firebase](FIREBASE_PREFLIGHT.md), [future stages](LIVE_COMMISSIONING_PLAN.md), [hardware](HARDWARE_ACCEPTANCE.md), [acceptance](ACCEPTANCE.md), [risks](RISK_REGISTER.md), [regression](REGRESSION.md), this inventory and [reproduction](README.md).
- `common.py` imports preserved synthetic support. `audit.py` verifies inputs and compares predictions. `classify.py` joins the SQL replay to the timeline. `security.py` and `boundary.py` test proof, review and incident behavior. `duration.py` and `reliability.py` measure time horizons. `diagnostics.py` and `preflight.py` are offline. `live_check.py` is a separately gated future tool. `figures.py` draws the results. `verify_package.py` checks the bundle.
- `results/baseline/` and `results/final/` each contain python, continuity and web JSON. `results/history/` contains bounds, crashes, replay, scenarios and transport JSON. `results/` also contains audit, boundary, classify, diagnostics, duration, firmware, preflight, reliability and security JSON, and the evidence, poll, queue and radio SVG plots.
- `entry.sha256` records selected inputs. `release.sha256` records the final code and validation files except itself. These are local hashes, without an external signature or custody guarantee.

No personal database, credential file, real radio registration, service account key, compiler binary, emulator state, full raw stream or SDK log is included.
