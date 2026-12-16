# FIREGUARD_DAY_3_BATCH_K_REPORT

16 December 2026 · D3-T14 and D3-T15 · Awaiting controller review

## Result

All 423 protected tests and 11 new automated tests passed. A separate production-build Chrome demonstration verified the synthetic three-room path through Python, fresh SQLite v2, background delivery, Firestore Emulator and the React dashboard. No live project, hardware, real sensor recording, notification, dependency installation, firewall change or Git write was involved. Detection settings, ML policy, event identities, predecessor protection, default capacity, demonstration preset, existing databases and Security Rules are unchanged.

## D3-T14

The [operator guide](dead-event-reconciliation.md) documents the human and JSON commands. The new read-only scanner accepts closed v1 and v2 checkpoint evidence, identifies pending, deferred and terminal rows, reports retry counters and due values, finds the oldest available age, traces blocked successors and compares receipt evidence when supplied. C01 is unverified without a matching receipt. SQLite lacks exact cause codes and attempt timelines. No event is retried, altered or disposed of. Tests checked unchanged file contents and modification time, missing and active files, failure handling, v1 compatibility and a deferred closure behind a dead predecessor.

## D3-T15

The [dashboard integration guide](dashboard-firebase-integration.md) describes the retained React components, separate standalone simulator and emulator viewer, configured streams, scoped Auth, checksums, listener cleanup and status limits. The viewer uses existing event documents. It exposes raw ADC, missing sensors, engine state, incident transitions and historical readings. It reports unavailable delivery health and local counts explicitly. The reader is synthetic-only. No physical exporter or custom server was added.

| Source time | Demonstration evidence |
|---|---|
| 70 s | [Three normal rooms](dashboard/normal.png) after 35 samples per room |
| 76 s | WATCH opened in B1-F1-R1. B1-F1-R2 had unavailable sensor values. |
| 78 s | [Critical escalation](dashboard/critical.png), one active incident. Idle readings became stale. Reload retained the incident with unknown initial age. Switching to an ungranted stream denied access and removed prior data. Returning and reconnecting restored the authorized stream. |
| 80–86 s | With emulators stopped, local processing continued. SQLite retained **4 pending, 10 deferred and 0 dead** after the worker deadline. The small admission limit was confined to the test. |
| 86 s | After emulator import and application restart the viewer first saw the prior critical state. The worker drained all 14 outstanding events. [Closure](dashboard/closure.png) appeared with UNKNOWN severity and zero active incidents. |
| 120 s | [Normal recovery](dashboard/recovered.png) after 180 synthetic readings in total. Final pending, deferred and dead counts were all zero. Sign-out removed room data. |

The browser was restarted between emulator phases. These results verify backlog recovery, reload and explicit reconnect. An uninterrupted browser spanning an emulator restart and a three-hour browser load remain untested. The emulators used 127.0.0.1 only and released their ports.

## Verification

| Suite | Passed | Failed | Measurement |
|---|---:|---:|---|
| Protected local Python | 392 | 0 | 180.53 s before adding reconciliation tests |
| Protected continuity prototypes | 16 | 0 | 151.74 s |
| Protected Firebase integration | 15 | 0 | 11 + 2 + 1 + 1 across phases, 3.02 + 1.27 + 1.16 + 2.08 s of pytest |
| New reconciliation | 4 | 0 | 0.41 s focused |
| New dashboard projection | 7 | 0 | 158.55 ms |
| **Distinct automated tests** | **434** | **0** | Browser workflow counted separately |

The final default Python discovery run passed **396/396** in 206.73 s, including the four focused cases. No double counting. TypeScript passed. Vite built 2,923 modules in 4.16 s. It warned about minified chunks over 500 kB, including the 549.81 kB lazy emulator and 776.01 kB main bundles. No existing npm test script was present. Browser checks passed against the production build. CLI SIGINT output occurred during intentional emulator shutdown. The delivery deadline during the outage was expected.

Two preliminary integration attempts exposed test assumptions. First, the closure assertion expected NORMAL immediately after restart. A separate temporary Python replay established UNKNOWN at closure and NORMAL at 120 s. Second, the extended fixture outgrew its 50-attempt restart budget. The final restart fixture allows 150 attempts to drain 14 retained events plus 51 further samples and transitions. Production settings stayed unchanged.

### Commands from repository root

```powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tools/check_continuity.py
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests/test_reconcile.py
Set-Location ..
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run build
node --experimental-strip-types --test detection-engine/tests/dashboard.test.mjs
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --dashboard
git status --short -uall
git diff --stat
git diff --cached --stat
git -c core.whitespace=cr-at-eol diff --check
```

## Review and owner decisions

The [checkpoint review](repository-checkpoint-review.md) lists accumulated changes, ignored files and proposed commit groups. K touched root ignore rules, three existing UI files and the untracked emulator runner. It added the scanner, two frontend modules, four test or demonstration files, five documents and four PNGs. No files were staged, committed or pushed.

The [owner guide](live-firebase-owner-setup.md) covers the future Spark setup, scoped identities, security and usage checks. No owner credentials or hardware are required to reproduce this batch. Before live work, the owner and controller must approve the site and acquisition binding, operator roles, data location, retention and quota policy. The current receipts cannot prove freshness or local sync status. Viewer sessions above 20,000 documents are refused. High transition volume or repeated listener reads may exhaust a free daily allowance.

**Recommended next task** — Review a minimal, scoped status and session-binding contract using emulator-only fixtures. Require expiry, wrong-session denial, accurate pending/deferred/dead counts and agreement between the local checkpoint and displayed synchronization state. Leave event bytes unchanged. Await approval before implementation.
