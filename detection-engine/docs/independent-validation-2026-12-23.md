# FireGuard independent software validation and stabilization

23 December 2026 · Windows · D:\rep\FireGuard

**Software checks passed with simulated inputs. Physical performance remains unverified.** One dashboard incompatibility and one firmware initialization error were corrected. The observed MQ-2 zero still needs a supervised measurement. Keep automatic clearance and deployment approval on hold.

## Starting point

`git status --short --branch` showed only `## main...origin/main`. HEAD and the local remote-tracking reference were `0a473861107294fcdf58a0a51bcb2ecb5fd7f525`, with 464 tracked files and no staged, modified or untracked paths. No fetch, reset, checkout, commit or push. Existing ignored builds, operational stores, credentials, registrations and historical reports were left in place.

| Evidence reviewed | Completed | Partial or pending |
|---|---|---|
| [Day 1](day1-results.md), `1d66441` | Offline rules, synthetic corpus, advisory forest and replay | Independent physical labels and calibration |
| [Day 2](day2-batch-d.md), [protocol](day2-protocol.md), `82a552f` | Serial framing, recording, monitoring, persistence and synthetic gateway tests | Field performance, radio and power faults |
| [Day 3 handover](day3-final-handover.md), [Batch M](day3-batch-m.md), `be00629`, `a610cdd`, `270ea2d` | Continuity, scoped Firebase viewer, write budget and commissioning controls | Live permissions, sustained delivery and operator procedures are separate checks |
| `ad3e38d`, `f8cb67f`, [Phase 4 handover](../validation/release_phase4/HANDOVER.md) | Restart proofs, sealed checkpoints, recovery guard and sensor diagnostics | Earlier stop report predates current HEAD. Its working-tree counts are historical. Freeze, blackout, repeated incidents and packaging remain review items |
| `0a47386`, [direct integration](direct-integration.md), [FG3 emulator](fg3-firebase-integration.md), [wireless guide](wireless-firebase.md) | The direct report supersedes [Section 1](section1-hardware-integration.md) for board deployment and enrollment. Current source includes local USB, commissioned export, RTDB relay and channel discovery | The direct report's 17-second run had no verified readings. The wireless guide records later cloud preparation. Neither establishes which image or signal produced the owner-reported zero. No provisioning repeated |

## Findings and changes

1. **Viewer lost a valid restart history.** After a restart during provisional recovery, the engine emits `requalifying` while rebuilding the clean streak. The receipt decoder threw `Invalid FG3 decision`. One rejected sample can invalidate an entire listener window or disconnect local polling. The decoder now recognizes this state, requires a recovering active incident for pending recovery, and displays “Recovery pending confirmation”. Unknown and inconsistent inputs still fail. The original peak, identity, confirmation timing and guard stay under engine control.
2. **Room1 set attenuation too early.** Both per-pin calls ran before the first conversion. The [Arduino ESP32 3.3.0 ADC implementation](https://github.com/espressif/arduino-esp32/blob/3.3.0/cores/esp32/esp32-hal-adc.c) and installed source show that single-pin configuration requires a channel already attached to the one-shot ADC. Room1 now sets the common attenuation for future channels after selecting 12 bits. Both analog inputs use the same range. **The installed default was already ADC_11db**, so this setup correction does not demonstrate a cause or cure for zero. Source compiled only, no board changed.
3. **Test preview conflicted with port 8443.** The automatic FG3 browser check now uses the actual OS-assigned IPv4 loopback port and asserts isolation. The existing listener was left alone. The interactive viewer, production origin and Firebase ports are unchanged.

No changes to detection thresholds, learning, models, incident rules, proof checks, database schema, deployment settings, notification paths or quotas.

## What ran

The tests cover the pipeline in linked software stages. RoomNode and ESP-M were simulated at their frame and byte-stream boundaries. No physical RF or serial data was acquired.

| Stage | Observed result |
|---|---|
| RoomNode → MainUnit | C++17 static checks covered layout, peer routing, discovery, association loss, timer rollover and warm-up. Synthetic signed FG3 frames reproduced the native field offsets. Injected MainUnit byte streams required a valid heartbeat and completed proof on channels 1, 6, 11 and 13. RoomNode chatter alone was insufficient. |
| Relay → receiver | Local Auth and RTDB with disposable identities rejected wrong roles, unverified users, invalid writes and out-of-scope rooms. After interruption the stale snapshot was skipped. Fresh proof advanced sequence 1 to 3 with the incident held. Reopened SQLite delivered through a mocked commissioned Firestore writer. |
| Authentication and SQLite | Invalid tags, incorrect or expired responses, duplicates, prior generations, late fills and replay after reopen did not supply fresh votes. Unresolved critical evidence was retained. Injected transaction failure rolled back the decision and cursor. Damaged sealed receipts were refused. |
| SQLite → Firestore emulator | Simulated a lost create acknowledgement, stopped Auth and Firestore, and kept acquiring locally. A second receiver restart occurred at provisional recovery. A deadline hold left **16 outstanding receipts** including closure. After import and reconnect, the queue drained with zero dead rows. **34 unique receipts**, **21 samples** in three rooms and **one incident ID** for open, escalation and close. Sequences 9–11 retained CRITICAL while requalifying. |
| Browser | Headless Chrome showed one critical alert for B41-F1-R1, no cross-room escalation, a verified timestamp, the three distinct gas values, a mobile layout, stale active state after reload, offline peers and closure after replay. Scoped rule checks denied unauthorized reads, over-limit queries, self-grants and client writes. |

Disconnected services, broken relay streams and injected transport failures modeled internet loss. The workstation's network remained unchanged. A wireless-only outage prevents new verified observations. A local USB receiver can continue while publication is down, subject to storage. Relay latest-value slots cannot reconstruct missed samples. These runs establish no live IAM, latency, billing, power-loss or real-world alarm performance.

### Detection observations

| Synthetic case | Result |
|---|---|
| Normal | Varying nominal observations with a configured falling optical response reached HEALTHY / NORMAL by sample 20 without an incident. The physical default is unknown polarity. |
| Nuisance and ramp | Six high-humidity observations with one gas spike of 970 did not open an incident. A 27–46 °C ramp at 1 °C per 2.1 s produced trend evidence and WATCH before 43 °C. This is one rejection case, not a false-alarm rate. |
| Optical, combined and sudden heat | Falling optical support produced WATCH at sample 3, continued optical plus gas produced WARNING at 6, and 60 °C produced immediate CRITICAL at 7 with the same ID. Existing tests cover rising, conflicting and unknown polarity. Unknown direction blocks optical support and automatic recovery. |
| Gas and missing data | 2100 ADC immediately opened CRITICAL. Seven subsequent zero readings held the same incident degraded. Missing or invalid channels did not train or clear. Valid siblings could still escalate. A high rail of 4095 retained the critical override. |
| Silence and recovery | No transition at 5.99 s, STALE at 6 s, OFFLINE at 14 s from the last proof. Neither silence transition renewed verification. SQLite reopened offline with the critical peak. The first fresh sample was RECOVERING. In a separate clean trace, four qualifying samples produced provisional recovery. Restart required four fresh samples plus a later corroborating proof to close with the original identity guarded. |

## MQ-2 investigation

- [Room1](../../firmware/Room1/Room1.ino) enables MQ-2 AO on GPIO34 and flame AO on GPIO35. Disabled or warming gas is explicitly −1, including after the reading buffer is zeroed. The warm-up latch uses 600,000 ms from initialization. Ten raw samples with 2 ms delays are integer-averaged. A sum of 0–9 yields zero. The installed core can also return zero on ADC initialization failure and does not expose the one-shot read status via `analogRead`. No evidence establishes which condition occurred on the board.
- [Reading layout](../../firmware/libraries/FireGuardCommon/src/FireGuardCommon.h) stores signed gas at offset 28. [RoomProof](../../firmware/libraries/FireGuardCommon/src/RoomProof.h) adds a four-byte prefix, giving bytes 32–35, followed by flame at 36–39. [MainUnit](../../firmware/MainUnit/MainUnit.ino) and the [relay](../../firmware/MainUnit/FirebaseRelay.h) hex-encode the FG3 bytes. [Ingestion](../src/detection_engine/proof.py) validates the fields individually. [Delivery](../src/detection_engine/delivery.py) preserves `payload.fields.mq2_adc`. [Viewer decoding](../../src/receipts.ts) uses this field for MQ-2 and `flame_adc` for optical.
- Reopened SQLite preserved −1 as unavailable/null, −2 and 4096 as invalid/null, 317 as 317, and 0 and 4095 as numeric saturated rails. Flame stayed 1867 in each case. Chrome displayed **310**, **Unavailable** and **0** in the three corresponding rooms. Zero carried **GAS SATURATED** and **DEGRADED**. No missing-to-zero conversion or field swap was reproduced. Zero cannot establish clean air.
- The historical [capture helper](../tools/section1_capture.py) counts post-warm-up, in-range numeric readings as full, including rails. Its five-sample count is a completeness check only. Inspect faults and actual counts separately.

### Owner checklist for a later supervised session

1. Identify the actual module, board revision, deployed image, room and last independently reconciled generation. Preserve any original timestamped zero record and note whether it came from simulator, local receiver or cloud. Do not repeat enrollment, reset counters or substitute the test build.
2. With power removed, have a qualified person trace **AO**, common ground, supply polarity, heater supply and conditioning network through to GPIO34. Check for shorts, loose connections, a swapped DO lead or confusion with GPIO35. Verify full-range output protection against the [ESP32 datasheet](https://documentation.espressif.com/esp32_datasheet_en.pdf). Never connect a 5 V output directly. Attenuation provides no overvoltage protection. Stop on uncertainty, damage, odor, unusual heat or instability.
3. After electrical clearance, use the actual module's specified supply and conditioning procedure. Record conditioning duration. [Winsen's MQ-2 specification](https://www.winsen-sensor.com/sensors/combustible-sensor/mq2.html) specifies over 48 hours of preheat under standard test conditions. The firmware's ten-minute exclusion is independent. Use ambient conditions only, without gas, smoke or flame challenges.
4. Use one approved local receiver with cloud publication disabled and the original matching checkpoint. Follow the [direct integration guide](direct-integration.md) and stop on registration, clock or generation holds. Record five or more advancing verified observations after warm-up, including UTC, room, sequence if available, MQ-2, flame, faults and severity. Compare the same source time in receiver output and dashboard. A cached value or absent proof cannot diagnose the sensor.
5. Have the qualified operator measure heater supply, module AO and conditioned GPIO34 relative to common ground under the same steady conditions. Compare with module specifications and the [ESP32 ADC measurable range](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html). Low AO points upstream to supply, sensor or module. Normal AO with near-zero conditioned voltage points to wiring or conditioning. A stable in-range pin voltage with repeated authenticated zero warrants a separate ADC/driver bench check. If receiver and viewer differ, retain redacted paired values and source times for software review. Do not share raw proofs or credentials.

## Commands and actual results

PowerShell from the repository root. The Windows Store Python alias was denied inside the sandbox. The same existing virtual environment ran successfully with command-scoped execution outside it. No packages were installed. Test groups overlap and should not be summed.

```powershell
$env:FG3_CXX='C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\x86_64-linux-android24-clang++.cmd'
$py = (Resolve-Path '.\detection-engine\.venv\Scripts\python.exe').Path
& $py -B detection-engine/tools/check_relay.py
node --experimental-strip-types --test detection-engine/tests/*.test.mjs
.\node_modules\.bin\tsc.cmd --noEmit
& $py -B detection-engine/tools/check_firebase.py --fg3
& $env:FG3_CXX -std=c++17 -Wall -Wextra -fsyntax-only -I firmware/libraries/FireGuardCommon/src firmware/tests/channel_checks.cpp firmware/tests/host_checks.cpp firmware/tests/enrollment_checks.cpp
Push-Location detection-engine
& $py -B -m pytest -q --tb=short -p no:cacheprovider tests
& $py -B -m pytest -q --tb=short -p no:cacheprovider tests/test_fg3_observations.py tests/test_prepare_initial.py tests/test_prepare_fg3.py tests/test_room_monitor.py tests/test_fg3_emulator.py tests/test_phase4_sensors.py tests/test_phase4_incident.py tests/test_restart.py
& $py -B -m pytest -q --tb=short -p no:cacheprovider tests/test_fg3_observations.py
Pop-Location
git diff --check
git status --short --branch
```

| Run | Result |
|---|---|
| Python 3.13.14 full discovery before the ADC edit and last two added cases | 678 passed in 200.39 s |
| Focused regression after ADC edit | 161 passed in 7.07 s |
| Final observation file including added zero and silence case | 10 passed in 0.61 s |
| Relay suite | 3 passed in 3.90 s. Disposable Auth and RTDB stopped |
| Node 24.13.0, TypeScript, C++17 | 23 Node tests passed. TypeScript and three C++ translation units exited 0 |
| FG3 loopback integration | Exit 0. Login, active incident, rules, outage, replay and closure passed. Emulator ports released. Temporary Vite build passed with the existing warning about chunks over 500 kB |
| Git whitespace check | Exit 0. Windows line-ending conversion warnings only |

**Compile-only Room1** used the installed 3.3.0 core, a copied sketch in a fresh ignored directory, a dummy peer, no enrollment material and the existing NVS guard linker option. Exit 0. Flash 924,831 / 1,310,720 bytes, static RAM 43,684 / 327,680 bytes. The copied sketch SHA-256 matched the edited file. No MainUnit change or new MainUnit device build. The synthetic build is unsuitable for deployment.

```powershell
$ErrorActionPreference='Stop'
$work=(New-Item -ItemType Directory -Path ("detection-engine/generated/adc-test-"+[guid]::NewGuid())).FullName
New-Item -ItemType Directory -Path "$work\Room1" | Out-Null
Copy-Item -LiteralPath firmware\Room1\Room1.ino -Destination "$work\Room1"
Set-Content -LiteralPath "$work\Room1\LocalConfig.h" -Encoding Ascii -Value 'static constexpr Binding gatewayPeer = {{2,0,0,0,0,4},"B9-F1-R1"};'
$cli=Join-Path $env:LOCALAPPDATA 'Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
$libs='D:\Final Year\Project Development\Ardruno\libraries'
$shared=(Resolve-Path 'firmware\libraries\FireGuardCommon').Path
Write-Output $work
& $cli compile --config-file detection-engine/generated/d03f-offline/offline.yaml --fqbn esp32:esp32:esp32:FlashSize=4M,PartitionScheme=default,DebugLevel=none,EraseFlash=none --library $shared --library "$libs\DHT_sensor_library" --library "$libs\Adafruit_Unified_Sensor" --build-property 'compiler.c.elf.extra_flags=-Wl,--wrap=nvs_flash_init' --jobs 4 --build-path "$work\build" "$work\Room1"
```

### Failures investigated

- First observation run had seven passes and one fixture failure. Constant humidity reached the stuck-channel rule before the intended clean recovery. Varying the simulated humidity exercised the intended precondition and all eight initial cases passed. No rule changed.
- The focused Node run initially had three passes and one `Invalid FG3 decision` failure. The new restart case passed after the decoder fix. The original Room1 source also failed the new ADC setup assertion before correction.
- The first automated preview exited on occupied port 8443 and the login fixture timed out. The emulators stopped normally. The isolated-port rerun passed. No outstanding test failure in the final runs.

## Remaining work and next phase

**Next phase — supervised ambient acquisition and MQ-2 diagnosis.** First correlate the voltage and authenticated data at the existing installation. Verify optical polarity independently before relying on optical evidence. Qualify wireless channel recovery and proof latency, separately supervised power-cycle and reservation continuity, and physical alarm behavior under an approved test plan. Keep automated release blocked.

Offline engineering still needs the [Phase 4 sensor limitations](../validation/release_phase4/SENSOR_RESILIENCE.md) investigated, especially short plausible freezes before stuck detection, repeated-event misses and complete blackouts. Review unseen restarts after guard retirement, storage exhaustion, retention and whole-store rollback. Reconcile packaging against the current tree before release. No earlier simulation metrics were treated as new results.

Review project usage, quota ledger, approved identities, production access and deployment separately. A two-second stream can exceed the existing daily write ceiling even for one room. No simulated emergency went to production, no real notification was sent and no operational credential, NVS, physical serial port or device was used.

## Modified files and final Git status

The five tracked edits cover the browser fixture, the emulator scenario, the dashboard regression, Room1 setup and receipt decoding. The two new paths contain this report and the observation regressions. No staging or commits. The compile scratch directory under ignored `detection-engine/generated/adc-test-*` is separate from prior evidence.

```text
## main...origin/main
 M detection-engine/tests/dashboard_browser.mjs
 M detection-engine/tests/fg3_checks.py
 M detection-engine/tests/fg3_dashboard.test.mjs
 M firmware/Room1/Room1.ino
 M src/receipts.ts
?? detection-engine/docs/independent-validation-2026-12-23.md
?? detection-engine/tests/test_fg3_observations.py
```
