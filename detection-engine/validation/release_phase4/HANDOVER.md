# FireGuard Phase 4 stop report

**19 December 2026 · Controller-requested stop.** Engineering and testing stopped. This is an interim handover. Final packaging and release sign-off remain pending.

## A. Executive decision

| Scope | Decision |
|---|---|
| Offline engineering candidate | **CONDITIONAL PASS** for continued review. Final release sign-off pending. |
| Firebase preparation | **CONDITIONAL PASS** for planning. Effective permissions **NOT VERIFIED**. |
| Physical deployment and automated clearance | **FAIL**. Keep blocked. |

## B. Results at stop

- [Regression](REGRESSION.md) increased from 525 to **602 passing tests**. Final groups were 552 Python, 16 continuity, 19 Node and 15 local emulator/browser tests. TypeScript, Vite, local rules, C++17 host checks and both synthetic ESP32 builds passed.
- [Incident integrity](INCIDENT_INTEGRITY.md) reproduced the Phase 3 fourth-clean-reading witness. It now stays active. There were zero splits in 100,000 trials at that boundary. In a further 20,000 targeted trials, 8,070 hidden timely resets at corroboration allowed historical closure with identity retained, and 8,065 at the next witness permitted a later new ID. These are deliberately constructed cases, not field rates.
- [Synthetic classification](SENSOR_RESILIENCE.md) improved rule recall from 66.69% to 71.93% and matched onsets from 2,639 to 2,780 of 3,600. Precision fell from 58.27% to 57.67%. Repeated events fell from 441 to 418 matches of 480. All 240 blackout events were unmatched.
- [Delivery](QUOTA_AND_DELIVERY.md) collected 36 versus 12 mock acknowledgements over about 12 seconds. Protected N=30 sampling reduced worst three-hour modeled demand from 19,150 to 9,256. The operational cap remains 18,000 daily. Sustained disturbance left 1,528,143 records including 11,334 incident envelopes queued after 30 simulated days with one hour offline daily.

## C. Implementation status

| Workstream | Offline status | Completed and pending |
|---|---|---|
| A. Incident integrity | CONDITIONAL PASS | Durable provisional state and identity guard. Physical finality fails across unseen resets. |
| B. Learned references | CONDITIONAL PASS | [Sealed restoration](REFERENCE_CONTINUITY.md), expiry, corruption quarantine and cold migration. Validate 900 s lifetime and physical sensor continuity. |
| C. Quota | CONDITIONAL PASS | Protected opt-in telemetry and adaptive reports. Sustained full-rate export fails. |
| D. Delivery | CONDITIONAL PASS | Paced lookahead, independent-room admission, retry fairness, storage pressure and durable acknowledgements. Capacity and terminal fences remain. |
| E. Optical polarity | CONDITIONAL PASS | Unknown or conflicting direction blocks unsafe recovery. Physical calibration pending. |
| F. Sensor faults | CONDITIONAL PASS | Valid sibling evidence survives bad inputs. DHT handling and gas warm-up wrap corrected. Plausible stuck values can evade early detection. |
| G. Security | CONDITIONAL PASS | [Seals, review, replay and identity checks](SECURITY_VALIDATION.md) passed offline. Whole-store rollback and live IAM remain unresolved. |
| H. Validation | CONDITIONAL PASS | Computational targets exercised. Final manifest, package verification and five documents pending. |

See [design](DESIGN.md), [implementation and rollback](IMPLEMENTATION.md) and [separate review](RELEASE_AUDIT.md). No operational detection threshold or ML model change.

## D. Computational evidence

[Experiments and timings](COMPUTATIONAL_VALIDATION.md) include 120,000 timing trials, 130 restart positions plus 130 first-loss variants, 1,052,784 transport arrivals, 262,144 protocol histories and 262,144 incident histories, 1,023 simultaneous three-room restart rounds, 1,800 distinct reference histories, 12,990 sensor fault histories, 3,125 operator sequences, 30 demand profiles and six outage projections. Five earlier, nine new and two review transaction cuts used isolated synthetic data. [Migration](results/recheck/migration_v5/persistence.json) preserved the source and prior identity on a rollback copy. [Replay](results/recheck/replay.json) recorded all 21,721 critical occurrences, with 250 unresolved on reopen.

[Accelerated duration](LONG_DURATION_VALIDATION.md) reached 3,888,000 rule evaluations and 2,160 opens and closes in 375.72 wall seconds. The separate three-hour SQLite profile measured 706.9 observations/s and 1.123/2.211/5.539 ms P50/P95/P99 processing. Sparse 30-day storage reached 34,398,208 bytes. These were synthetic runs on an eight-logical-CPU host. Repeated runs are excluded from independent coverage totals.

## E. Remaining priorities

1. **Critical** — Preserve the distinction between historical recovery and an actual physical all-clear. Resolve required continuity after guard retirement and keep automated release blocked.
2. **Critical** — Investigate repeated-event misses, blackouts and the frozen-input witness that closed at q6 before detection at q10. Require separate qualified hardware, polarity, power-cycle, NVS, radio and actuator acceptance.
3. **High** — Resolve sustained queue growth, retention and disk exhaustion before continuous export. FG3 remains local only. Verify cloud permissions separately.
4. **High** — Establish trusted rollback controls, site review procedures, installation identity, learning-age acceptance and a safe migration plan before any operational cutover.
5. **Packaging** — Complete `ACCEPTANCE.md`, `RISK_REGISTER.md`, `HARDWARE_ACCEPTANCE.md`, `INVENTORY.md` and `README.md`. Generate `release.sha256` only after final edits. Run [verify_package.py](verify_package.py) end to end and reconcile links, charts, hashes and final file counts. The history-only check passed. Three SVG charts, 25 JSON summaries and the experimental scripts are present. This report is the thirteenth of 18 requested documents.

## F. Repository

Branch `main`, unchanged HEAD `ad3e38d1271edcb1948c21ce05b73db69f27c48d`. Entry had 200 tracked files, 12 modified, 155 untracked and zero staged. At stop there are 17 modified tracked files, inherited work and new untracked files, with zero staged. The [entry manifest](entry.sha256) covers 355 paths. All 147 historical artifacts and the 64 Phase 3 pins at entry were verified, using archived preimages for changed source files. The approved forest SHA-256 is `38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.

Tracked modifications including inherited work cover `detection-engine/pyproject.toml`, engine modules `background, baseline, gateway, monitor, operational, outbox_v2, runtime, runtime_status, sources`, `dashboard_status.test.mjs`, both firmware sketches, `FireGuardCommon.h`, `host_checks.cpp`, `Emulator.tsx` and `receipts.ts`. Phase 4 also updated inherited untracked `proof.py`, `proof_store.py`, `restart.py` and `test_release_phase3.py`. New engine modules are `fg3_upgrade.py`, `recovery.py`, `references.py` and `sensor_health.py`, plus four `test_phase4_*.py` files and this package. Preserve the entire working tree. HEAD alone cannot reconstruct it.

No commit, push, live Firebase access, credential creation, billing or IAM change, hardware interaction, firmware upload or private operational database modification. Automatic review blocked a rerun into the earlier results location over possible overwriting. The successful migration rerun used a fresh subdirectory.

## G. Next session

First finish offline packaging and review. For any separately authorized Firebase work, follow [readiness requirements](FIREBASE_READINESS.md). Confirm project and region, private registration and binding digest, independent Sender and Reporter identities, trusted workstation, reconciled ledger and usage, prior authorization, reviewer and cleanup owner. Limit the first authorization to metadata checks. Require a separate decision before any write.

## H. Recommendation

Retain the offline candidate for corrective engineering. Withhold final release acceptance, continuous export and physical deployment. No Session 2 action has started.
