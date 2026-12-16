# FIREGUARD_DAY_3_BATCH_L_REPORT

D3-T16 and D3-T17 · 16 December 2026 · Controller review requested

## Result

**455 distinct automated tests passed** including all 434 protected cases. The separate browser, bound Security Rules and remote marker checks passed. The demonstration used synthetic data, an isolated Chrome profile, fresh SQLite v2 checkpoints and localhost Firebase emulators. It did not use physical sensors, a live tenant, paid resources or emergency notifications. No dependency, firmware, Windows security, detection threshold, ML policy or existing event identity change was necessary. No owner database was migrated and no dead event was disposed of.

## Implementation

- [Session binding](session-binding.md) adds an explicit one-to-three-room Gateway and RoomNode registry. The acquisition and presentation IDs are pinned in the creation transaction for opted-in v2 databases. The runtime rejects incompatible reopens, out-of-scope inputs and mismatched background adapters. The emulator compares the session marker before use. The serial protocol cannot confirm RoomNode reboot or transmitter identity.
- [Runtime status](runtime-status-contract.md) provides detection, acquisition, storage, synchronization, last update, expiry and separate pending, deferred and dead counts. A 15-second sampling gate and single-slot worker keep network requests outside the detection transaction. Expiry at 35 seconds hides old health and counters. Operational publishing remains disabled.
- [Dashboard scalability](dashboard-scalability.md) keeps the React design and replaces the full-session read with per-room state and telemetry windows plus a separate incident query. The maximum live window is 243 event slots for three rooms. Event data, session marker and status are read through the official SDK. Each history page uses a 60-document cursor. The viewer selects new bound sessions. Prior unbound receipts remain unchanged but have no bound-view query fields.

## Browser evidence

The [test driver](../tools/check_dashboard.py) and [Chrome automation](../tests/dashboard_browser.mjs) exercised the production build. Time below is simulated source time except where noted.

| Scenario | Result |
|---|---|
| Three rooms, healthy heartbeat and live sensors | [Normal](dashboard-l/normal.png). The operator had a scoped session grant. |
| WATCH opening, escalation, missing channels | [Critical](dashboard-l/critical.png). The first room escalated and the second showed unavailable values. |
| Reload, denied session, switch back, reconnect | Old data cleared on denial. The authorized view restored. |
| Firestore and Auth stopped | [Expiry](dashboard-l/expired.png). The status write failed and event dispatch paused. Local processing still recorded closure. The browser hid expired health. |
| Same browser page after actual emulator export, shutdown and import | [Backlog](dashboard-l/backlog.png). Browser time origin matched. It received 4 pending, 10 deferred and 0 dead. The four-slot test limit deliberately induced deferral. |
| Delivery resumed | [Closure](dashboard-l/closure.png) with UNKNOWN at 86 s. [Recovered](dashboard-l/recovered.png) at 120 s with healthy synchronization and zero outstanding rows. |
| Three hours of synthetic input | [Older pages](dashboard-l/large.png) and [latest pages](dashboard-l/latest.png). Both cursors moved while the current CRITICAL incident and 10,800 s room readings remained visible. Sign-out removed data. |

The worker delivered the first 202 receipts for 180 readings. The rest of the 16,200-reading demonstration used 21,361 additional engine envelopes bulk-seeded into the local emulator for scalability testing. All corresponding SQLite rows remained intact in the disposable fixture. The browser handled 21,563 event documents across the session. This is an accelerated fixture, not a three-hour real-time throughput, full worker-drain or live durability result.

## Verification

| Suite | Protected | New | Result |
|---|---:|---:|---|
| Local Python | 396 | 16 | 396 passed in 189.10 s and 16 passed in 0.63 s separately |
| Continuity prototype | 16 | 0 | 16 passed in 155.45 s |
| Firebase integration | 15 | 0 | 11 first, 2 v2, 1 offline, 1 restart in 2.34, 0.95, 0.99 and 1.13 s respectively |
| Node dashboard | 7 | 5 | 12 passed in 167.24 ms |
| Total | 434 | 21 | 455 passed, zero final failures |

The standalone browser workflow and SDK permission assertions are additional checks outside those counts. Bound rule checks permitted a scoped 60-document list, denied 61 and unbounded requests, denied status, marker and grant mutation, and rejected cross-session, operational and unauthenticated access. All observed emulator TCP listeners used 127.0.0.1. The intentional outage produced a deadline pause, a publication warning and CLI shutdown messages. The runner verified port release.

TypeScript passed. Vite built 2,925 modules in 4.97 s. Minified main and lazy Firebase bundles were 776.14 and 561.10 kB, above the 500 kB warning threshold. Windows Application Control blocked the optional oxfmt native binding during a help check. It was left blocked. No formatter or package was installed.

During development TypeScript caught a missing import and registry typing issue. Two stricter browser attempts caught a premature assertion caused by matching footer text before an asynchronous incident page loaded. The final test waits for the exact incident timestamp, checks every row is older and verifies return to the newest page. The chart now spans its actual 60-record page. The bulk fixture waits until the previous status expires before capturing evidence.

### Commands from the repository root

```powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tools/check_continuity.py
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests/test_session_status.py
Set-Location ..
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run build
node --experimental-strip-types --test detection-engine/tests/dashboard.test.mjs detection-engine/tests/dashboard_status.test.mjs
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --dashboard
git status --short -uall
git diff --numstat
git diff --cached --stat
git ls-files -ci --exclude-standard
git -c core.whitespace=cr-at-eol diff --check
```

The default suite ran before the new Python file was added. Re-running default discovery now includes those 16 cases. Count them once. The final accelerated extension took 31.94 seconds including SQLite processing and emulator seeding.

## Release decision

[Exact staging manifest and proposed message](release-checkpoint-plan.md) cover 12 tracked modifications and 92 untracked files. The npm lock accounts for about 95.7% of tracked line changes. Secret-pattern and exclusion checks are documented there. The index remains untouched.

The [updated owner guide](live-firebase-owner-setup.md) covers Auth, IAM, rules, indexes and commissioning. A nominal three-room run uses 16,200 telemetry writes, 720 periodic status writes and two setup writes. That leaves 3,078 daily writes for transitions and other activity under the [Spark allowance](https://firebase.google.com/docs/firestore/quotas), before restart or boundary allowances. The stress fixture alone exceeds that daily budget. Combined quota enforcement is a remaining live-readiness task.

The owner must approve the real site and device mapping, operator access, region, retention, budget reserve and project before any physical or live deployment. Release review must cover the new indexed receipt scope and a separately designed physical adapter. Actual IAM behavior, production indexes, hardware and field reliability remain unverified. No staging, commit, push or provisioning was performed. Await controller approval.
