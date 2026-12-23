# F1-A · Authenticated FG3 delivery and dashboard

22 December 2026 · **Synthetic emulator integration validated.** See the [direct integration report](direct-integration.md) for the later local receiver and commissioned delivery path. The physical registration remains local.

## Gap and scope

The gateway's `RestartRuntime` already commits verified observations, room state, recovery guards and queued events to a version 5 SQLite checkpoint. It explicitly rejects pinned destinations and both generic remote workers. Telemetry defaults to off. The existing [commissioning path](operational-firebase-readiness.md) requires a pinned operational binding, approved identities and a quota ledger. These requirements conflict by design. The existing background worker also selected continuity scheduling by checking for schema version 2.

The viewer already supported standalone simulation, synthetic Firebase sessions and separately commissioned operational builds. Its source time was elapsed seconds, and recent listener activity could reflect delayed data. Initial readings could lack a state transition. The standalone notification inbox remains simulated. No external alert channel was added or exercised.

## Implementation

1. `FG3EmulatorRuntime` requires a synthetic binding, a separate checkpoint and full telemetry. The existing gate checks the room, authenticated frame, ordering and timely challenge response. Rejected or pending evidence stays local. A silence tick can report stale or offline health without verifying a sample or closing an active incident.
2. SQLite commits the cursor, state, incident changes, event bodies and local event seals together. A separate policy identity prevents reopening a normal FG3 database for this purpose. The worker checks seals before dispatch and the store checks them at startup. Raw frames, proofs, keys and seals stay local. The browser trusts the gateway projection and checks the receipt checksum and scope. It does not independently authenticate radio traffic.
3. Explicit `start_emulator(attempts=..., rate=...)` uses only the guarded demo adapter. The owner polls delivery and status during idle periods too. Per-room transition ordering, deferred rows, fair telemetry scheduling and exact duplicate acknowledgement reuse the continuity outbox. Service, deadline and unavailable holds retry after 1, 2, 4 seconds and so on up to 30 seconds within the attempt budget. Configuration, permission and storage holds require investigation. Conflicting receipts remain dead for reconciliation. Offline retention depends on free disk.
4. Under `environments/synthetic/streams/{stream}/sessions/{demo_id}`, the marker binds the exact acquisition and room aliases. `events/{idempotency_key}` uses the existing body, checksum, acquisition, source elapsed time and sample, state or incident indexes. The v1 `payload.fg3` extension includes gateway verification UTC milliseconds, null on silence. Telemetry includes severity, incident, health, faults, recovery and the stale threshold. `runtime/current` adds bounded per-room proof coverage and review flags to the existing expiring status.
5. The FG3 viewer selects the latest source decision per room across separately arriving telemetry and transitions. Missing channels show **Unavailable**. The demo marks readings stale at six seconds, on listener loss or without current status. Status expires at 35 seconds. Silence reaches offline at 14 source seconds. Last reported critical states and incident history remain visible. Gateway verification time depends on clock agreement and does not establish physical acquisition time.

## Validation

| Check | Result |
|---|---|
| Python regressions | 649 passed in 189.37 seconds, zero skips. Includes seven new FG3 integration cases and both offline C++ syntax checks using the NDK target wrapper. |
| FG3 tests | Signed three-room fixtures, rejected and duplicate frames, bad proofs, atomic rollback, altered receipts, target rejection, attempt limits, outage recovery with and without restart, escalation and closure. |
| Dashboard | 22 Node tests passed. TypeScript and Vite production build passed. Vite warned about chunks over 500 kB. |
| Auth and Firestore | Loopback checks passed. The fixture lost a create acknowledgement, stopped both emulators, retained 11 offline receipts including closure, reopened SQLite and restored the emulator export. Firestore contained 28 unique receipts including 17 samples across three rooms and one incident ID for open, escalation and closure. No dead rows. |
| Browser and rules | Headless Chrome signed in, showed all four sensors, a verified timestamp and a missing gas channel, retained the incident on reload and showed stale data, offline rooms and closure. The emulator denied unauthenticated, cross-session and operational reads, oversized queries, client writes and self-grants. Test ports were released. |
| Longer synthetic schedule | Replayed all 450 demo observations locally and reopened with all 539 queued receipts. The interactive five-minute sign-in flow was not separately exercised. |

## Start from PowerShell

Use the existing project virtual environment, Node dependencies, Chrome and [cached emulator and JDK](firebase-emulator-setup.md). Use a clean shell without cloud credentials or commissioning settings. Keep ports 4400, 4500, 8080, 8443, 9099 and 9150 free. No Firebase login, deployment or device is needed.

**Automated end-to-end run** builds in a temporary directory, starts the emulators and browser, tests outage and restart, then shuts down.

```powershell
Set-Location D:\rep\FireGuard
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --fg3
```

**Interactive demo** uses two PowerShell windows. In the first window run

```powershell
Set-Location D:\rep\FireGuard
npm.cmd run dev -- --strictPort
```

In the second window run

```powershell
Set-Location D:\rep\FireGuard
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --fg3-demo
```

Choose a new disposable password of at least eight characters at the hidden prompt. When the fixture announces readiness, open [the local FG3 viewer](http://127.0.0.1:8443/?mode=emulator&session=fg3) and sign in as `demo@example.invalid` with that password. Select **Lab / FG3 verification** if needed. The fixture cycles synthetic events for about five minutes and removes its disposable data on normal exit. Stop Vite with Ctrl+C. Use a fresh browser session for another run.

**Regression commands** use the locally installed NDK for two offline syntax checks.

```powershell
Set-Location D:\rep\FireGuard
.\node_modules\.bin\tsc.cmd --noEmit
node --experimental-strip-types --test detection-engine/tests/*.test.mjs
Set-Location detection-engine
$env:FG3_CXX = 'C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\x86_64-linux-android24-clang++.cmd'
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short
```

## Remaining work and approvals

- Resolve ESP-M USB instability. Once authorized for hardware testing, verify enrolled gateway and room mappings, optical polarity, sensor availability and clocks. Use the existing local-only `live` command with a new private database, `--continuity`, the matching unpinned operational binding, enrollment file and exact source and rooms. Check proofs, repeated frames, loss, resets, health and guarded recovery against local evidence. Keep synthetic fixtures separate.
- The coordinator must approve any operational FG3 export design, destination-bound checkpoint policy, exported fields, retention, retry budget, reconciliation and pilot access. Follow the [owner checklist](live-firebase-owner-setup.md) for IAM, quota, reader claims, indexes, rules and viewer origin. A separate reviewed implementation and supervised verification are required before operational delivery. No flag here enables it.
- No physical validation, production Firebase access, firmware or enrollment changes, notification delivery, historical evidence edits or commits were made.

## Files

Paths below are relative to the repository root.

| Area | Created | Modified |
|---|---|---|
| `detection-engine/src/detection_engine/` | `fg3_emulator.py` | `background.py`, `runtime.py`, `runtime_status.py` |
| `src/` | — | `Emulator.tsx`, `demo-sessions.json`, `receipts.ts` |
| `detection-engine/tests/` | `test_fg3_emulator.py`, `fg3_checks.py`, `fg3_dashboard.test.mjs` | `dashboard_browser.mjs`, `session_rules.mjs` |
| `detection-engine/` | `docs/fg3-firebase-integration.md` | `tools/check_firebase.py` |
