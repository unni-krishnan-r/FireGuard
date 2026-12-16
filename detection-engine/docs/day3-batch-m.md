# FIREGUARD_DAY_3_BATCH_M_REPORT

16 December 2026 | Local release and commissioning safeguards

## Release decision

All 455 protected tests and 23 additions passed. The controller can review both local checkpoints. Cloud commissioning remains disabled. No live connection, deployment, keys, billing, hardware operation, owner database migration or Git push was performed.

| Local checkpoint | Identification |
|---|---|
| Approved A–L work | `a610cdd63bcc8732725c06c64e94c00d46082c82` |
| Batch M | `Protect Firestore write budgets and gate operational commissioning`. Resolve the commit containing this report with `git log -1 --format=%H -- detection-engine/docs/day3-batch-m.md`. |

The approved [manifest](release-checkpoint-plan.md) matched 104 paths, comprising 12 modified and 92 new files. Review included engine and dashboard source, sanitized firmware working copies, regression and integration tests, documentation and evidence, dependency files, emulator configuration, rules and indexes. Ignore checks covered original private files, credential and environment files, local databases, tools, exports, builds and logs. Pattern scanning found no candidate secrets in 173 Git-visible text files before the first commit. Pattern matching cannot guarantee absence of secrets.

All 710 added npm package entries were reachable from Firebase JS 13.5.1 and Firebase CLI 15.40.0 through the resolved dependency graph, including peer and optional edges. Checked version ranges, npm registry HTTPS origins and integrity metadata. No retained package versions changed or disappeared. Install scripts were flagged on `@firebase/util`, `protobufjs` and `re2`. This checks lock consistency only. Batch M adds no dependencies.

## Changes and evidence

- [Combined quota accounting](firebase-quota-protection.md) shares one operator-initialized ledger per project across restarts, presentations and SDK workers. The ledger reserves a unit before every write, including ambiguous outcomes and retries. The default cap is 18,000 per Pacific day. The final 100 units are reserved for transitions and session markers. The approximate reset, clock checks, storage failures and manual recovery are documented. The cap cannot measure remaining cloud allowance.
- v2 retains deferred telemetry while making room for eligible critical transitions. Full exhaustion suspends delivery without settling events. The status display expires after 35 seconds without updates. Local detection and incident persistence depend on healthy storage. Thresholds, ML authority, identities, firmware and general and demonstration capacities are unchanged.
- [Operational readiness](operational-firebase-readiness.md) covers an opt-in Python API, separate impersonated users of the official SDK, exact session and database checks, immutable create and duplicate handling, finite RPC deadlines and a separately enabled browser viewer. See the access matrix for the reporter's broader database update capability. The serial CLI remains local. No real IAM, region, index readiness, auth flow or provider behavior has been certified.
- The three-room, three-hour estimate is 16,921 units before transitions and retries. Allow for separate reads, including reconnects. Three viewers can already exceed the documented daily read allowance. Start with one.

## Verification

Run the following from the repository root with installed dependencies. The last three commands inside the engine directory use the existing virtual environment. The targeted run overlaps discovery.

```powershell
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run build
node --experimental-strip-types --test detection-engine/tests/dashboard.test.mjs detection-engine/tests/dashboard_status.test.mjs detection-engine/tests/commissioning.test.mjs
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --dashboard
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --operational-rules
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tools/check_continuity.py
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests/test_commission.py
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short
```

| Suite | Protected | Added | Passed | Execution |
|---|---:|---:|---:|---|
| Python discovery | 412 | 19 | 431 | 179.49 s |
| Continuity prototype | 16 | 0 | 16 | 142.58 s |
| Firebase emulator integration | 15 | 0 | 15 | Four groups in 1.84, 0.92, 0.92 and 1.44 s |
| Dashboard Node tests | 12 | 4 | 16 | 169.59 ms |
| Distinct total | 455 | 23 | 478 | Zero final failures |

Additional checks outside the count passed. The 19 focused Python tests took 1.17 s. The operational rules harness passed in 6.44 s on loopback. Verified scoped access, cross-session and stream denial, unauthenticated, unverified and unassigned denial, query bounds of 60 and rejection of client writes. Chrome stayed open through the intentional outage and restart. Deadline, failed status and shutdown messages were expected. Four pending and ten deferred drained to zero with zero dead. The demonstration ledger recorded 207 reservations for 202 events, three status writes, one marker and one emulator grant. The separate synthetic bulk loader seeded 21,361 more records in 26.31 s to exercise pagination over 21,563 documents. Bulk seeding demonstrates neither operational capacity nor metered delivery. Test captures now use temporary storage.

TypeScript passed. Vite built 2,925 modules in 4.09 s with a size warning for 561.75 and 776.16 kB minified chunks. Early runs exposed a worker flag incorrectly inferred from mock objects, an indentation error affecting collection and emulator checks, and two incorrect fixture assumptions about initial sensor health. These were corrected and rerun without weakening the protected assertions.

## Approval gates

Follow the [owner guide](live-firebase-owner-setup.md) and [Day 4 handover](day3-final-handover.md). First review both commits and approve project, region, room registration, IAM risk, retention and operators. Separately approve configuration and deployment. Verify quota and acquire explicit permission before an empty-checkpoint marker and status pilot. Stop on any unexpected access, destination, cost or usage. Live acquisition requires later authorization.
