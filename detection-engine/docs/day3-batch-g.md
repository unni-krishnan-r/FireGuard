# FIREGUARD_DAY_3_BATCH_G_REPORT

16 December 2026 · D3-T09 and D3-T10 · Controller review requested

## Outcome

Both improved sketches compiled offline and all **359 protected Python tests passed**. Original firmware hashes match. The fixed-channel approach removes the Main Unit's router dependency. Sender validation, queue diagnostics and bounded radio recovery are implemented in separate sanitized sources. Firebase preparation is documented. **Emulator execution is blocked by missing dependencies.** No live service, physical test, upload, notification, installation, commit or push occurred.

## D3-T09 | Evidence

[Build record, exact commands and SHA-256 values](firmware-reliability-improvements.md) · [Working firmware](../../firmware)

| Verification | Result |
|---|---|
| Original Main Unit and Room1 | Both SHA-256 values matched the protected copies before and after. |
| MainUnit, ESP32 core 3.3.0 | Exit 0, 62.998 s. Flash 903,219 bytes (+304), static RAM 43,404 (+16). |
| Room1, same target | Exit 0, 67.433 s. Flash 921,067 bytes (-164), static RAM 43,540 (+16). |
| Compiler diagnostics | One legacy core touch API warning per build, unchanged from F. No sketch warnings. |
| Shared header checks | Both ESP32 builds enforce the 40-byte ABI and offsets. Clang C++17 compile-time sender, room, fake queue, counters and retry checks passed. |
| Decoder compatibility | Synthetic DATA / RX / rollover smoke check passed with the final format strings. Existing serial and capacity subset passed 31/31 in 23.41 s. |

MSVC lacked Windows SDK headers and Application Control blocked the standalone trial binary. The final test uses compile-time evaluation without a host executable. Security settings remain unchanged. No claims about over-air delivery, actual queue pressure, ADC calibration, physical channel stability or firmware runtime on a board.

The laptop retains upstream connectivity via its own network. Both ESP32s use channel 1 and the station interface without a router association. Gateway validates one to three private sender-room assignments. The MAC allowlist cannot authenticate senders cryptographically. A full queue drops the incoming packet with an explicit counter. Startup has five attempts per boot, spaced five seconds apart after failure. Missing local registration fails closed. USB stays at 115200 baud, with seven CSV fields, two-second node sampling, original pins and missing-value conventions.

## D3-T10 | Readiness and limits

- [Environment findings, official sources, approval-gated commands and adapter design](firebase-environment-readiness.md). Node 24.13.0, npm 11.6.2 and Python 3.13.14 are available. No discoverable Firebase CLI, project JS SDK, venv Admin SDK or Firestore emulator. Auth emulator requires the CLI. Unity's private JDK 17 is insufficient for the reviewed CLI. Recommend standalone JDK 25. No emulator readiness claim.
- [Room and session registration](room-session-registration.md). Bind one to three owner-verified rooms to an immutable site, Gateway, revision, demonstration ID and acquisition ID. Preserve the same binding through restart. Isolate synthetic data and replay. Hold uncertain boot history or legacy pending rows without verified provenance for reconciliation. No identity or checkpoint changes.
- **Future integration only.** Keep SQLite with one owner. Hand one immutable request at a time to a bounded SDK worker. Acknowledge committed creation or a verified identical receipt. Preserve C01 conflicts and pause for exhausted quota, uncertain scope or outage. A three-hour mixed simulation would require 16,286 writes with two markers. The repeated-loss profile would require 48,422 and cannot fit one Spark day. These are projections based on earlier local simulations.
- **Open stop condition.** [Gateway capacity](gateway-capacity-configuration.md) retains the 75,000-row preset and 10,000-row default. Pending and dead events count. A full queue can roll back the checkpoint including a critical incident and stop acquisition. Alerts and preflight reduce exposure. The worker alone cannot fix this. No transaction redesign, threshold or ML policy change.

## Python regression

PowerShell from repository root. Run the first line separately for baseline and final regression, and the second from the root for the focused subset.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_firmware_serial.py tests/test_gateway_capacity.py
~~~

| Run | Passed | Failed | Pytest warnings | Time |
|---|---:|---:|---:|---:|
| Baseline | 359 | 0 | 0 | 34.19 s |
| Focused subset | 31 | 0 | 0 | 23.41 s |
| Final | 359 | 0 | 0 | 33.42 s |

The subset is included in 359. No new Python tests. Firmware checks are separate. No regression test was removed or weakened.

## File and Git accounting

Branch main, HEAD `be00629798043190222220ef0034cf659b8f257e`, Python 0.2.0rc1. Eleven new untracked files for G. No tracked edit from this batch.

| Added path relative to repository root | Purpose |
|---|---|
| firmware/.gitignore | Exclude local bindings and generated build artifacts. |
| firmware/MainUnit/MainUnit.ino | Gateway station setup, validation, queue and diagnostics. |
| firmware/Room1/Room1.ino | RoomNode station setup, peer and sensor loop. |
| firmware/libraries/FireGuardCommon/library.properties | Discover local shared Arduino headers. |
| firmware/libraries/FireGuardCommon/src/FireGuardCommon.h | Wire ABI, validation, counters and retry state. |
| firmware/libraries/FireGuardCommon/src/FireGuardRadio.h | Fixed-channel initialization, diagnostics and recovery. |
| firmware/tests/host_checks.cpp | Portable synthetic compile-time checks. |
| detection-engine/docs/day3-batch-g.md | Consolidated review record. |
| detection-engine/docs/firmware-reliability-improvements.md | Build and compatibility evidence. |
| detection-engine/docs/firebase-environment-readiness.md | Prerequisites, quota and integration plan. |
| detection-engine/docs/room-session-registration.md | Minimal identity and recovery model. |

The inherited tracked diff remains three files, +210/-10 in detection-engine under src/detection_engine/delivery.py, src/detection_engine/gateway.py and tests/test_day3_contract.py. Git reports future LF-to-CRLF conversion for those three. Prior untracked reports, tests, fixtures and tools remain in place. Generated verification work is ignored. No originals or private headers staged.

## Owner assistance and next decision

1. Privately verify station addresses and room assignments, target boards and channel suitability before any separately authorized hardware session. Do not send passwords or keys.
2. Approve the reviewed dependency set and emulator-only scope if proceeding. No Firebase account, paid plan or production credentials needed for that test.
3. **Recommended next task** — prove the smallest Firestore receipt flow on a demo-prefixed loopback emulator with an isolated outbox copy. Verify first create, lost ACK, identical retry after sender restart, changed-body rejection, original preservation, wrong-key retention and no live fallback. Keep production delivery disabled. Track full-outbox detection continuity separately for an explicit design decision.

Stopped for Main Project Controller review.
