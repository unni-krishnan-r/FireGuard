# FireGuard direct integration · 22 December 2026

**26 December update.** For the paired ESP1 site, begin with [H4.15 read-only preflight and supervised recovery](H4.15_SECURE_GENERATION_RECOVERY_REPORT.md#owner-procedure). The ordinary launcher below resumes an already verified local boot.

This guide describes the deployed USB version. The [wireless MainUnit and Firebase guide](wireless-firebase.md) covers the prepared upgrade and its separate deployment requirements.

## Start FireGuard

Run this from PowerShell under the Windows profile that owns the existing registration.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard'
npm.cmd run monitor
```

Choose a temporary 16–128 character printable ASCII passphrase at the hidden prompt. The browser opens [the local monitor](http://127.0.0.1:8765/?mode=local). Unlock with that passphrase and select a room or chart signal. Use **Lock viewer** to leave the receiver running, or Ctrl+C in PowerShell to stop. Use the same command to resume. The launcher builds from installed dependencies, uses the existing registration and retains the private SQLite checkpoint and elapsed-time origin. Preserve both files under `%LOCALAPPDATA%\FireGuard\private\C3D-ESP1\working`. No device setup or firmware command is part of this workflow.

The app automatically selects a single compatible serial port. If more than one already exists, select the known gateway interface using `npm.cmd run monitor -- --port COM7` with the correct port name. It keeps reset lines inactive and sends only FG3 challenges after a MainUnit status line and an authenticated observation. The status line identifies a protocol, not a trusted sender. Existing registration, reservation, proof and persistence checks still apply. Never guess a generation on a hold.

**Local receiver** describes the browser connection. **MainUnit connected** requires the gateway heartbeat. **Receiving** requires a fresh verified room reading. An offline room, missing measurement or stale value is not an all-clear. An open incident stays visible during signal loss.

### Current integration result

The deployed [radio configuration](../../firmware/libraries/FireGuardCommon/src/FireGuardRadio.h) disables Wi-Fi association and uses fixed-channel ESP-NOW. [MainUnit](../../firmware/MainUnit/MainUnit.ino) exposes a bidirectional USB serial protocol at 115200 baud. There is no home-network HTTP, MQTT, TCP, UDP or direct Firebase interface in this build.

The 17-second local application run received RoomNode output only. Room B1-F1-R101 progressed through STALE to OFFLINE with UNKNOWN severity and zero verified observations. No temperature, humidity, MQ-2 or flame data was available. A running MainUnit serial feed is the remaining input dependency. The app can remain open without it.

TypeScript, the local build, npm launcher and Chrome viewer passed. An injected byte stream verified that RoomNode text alone triggers no challenge, a valid FG3 exchange opens a critical incident, and the incident and cursor survive a disconnect and SQLite reopen. This was a software fixture.

## Application and delivery

The existing dashboard charts temperature, humidity, MQ-2 ADC and flame ADC. It shares one room view across the local receiver, emulator and commissioned viewer. It shows per-room values, proof time in UTC, source elapsed seconds, health, missing channels, severity, incident history and connection state. An open critical incident shows an on-screen emergency alert with its room and incident ID. Stale data retains its last reported incident. Only a reported closure clears it. Locking the local screen drops its in-memory login. Local history displays up to 60 recent samples per room and 60 incidents. The private SQLite checkpoint retains the underlying events.

The local dashboard serves a bounded read-only projection on IPv4 loopback. Only the receiver thread reads SQLite. It verifies the local receipt seals and the browser validates scope, checksums and freshness. The independent local viewer passphrase lasts for one run. No device keys, raw frames or proof packets are sent to the browser. Use a trusted laptop. This prototype is experimental, with no emergency dispatch, SMS or push delivery.

The physical registration has no Firebase destination. Local records stay local. An independently approved pinned registration, dedicated checkpoint, approved principals, quota ledger, deployment settings and access grants are required before [operational commissioning](operational-firebase-readiness.md). Use `CommissionedRuntime(cfg, keys)` with full telemetry and `plan.start(rt)` for FG3. Feed serial input through `rt.process` with `outbound=rt.requests`. Set `fg3: true` only on the corresponding approved viewer registration. Never retarget a local database or enable production for this demo.

Commissioned receipts use the existing room, acquisition, stream and session indexes. Only authenticated decisions and explicitly unverified silence transitions enter the projection. The dedicated workers retry transient failures within their attempt budget, preserve pending events across restart and acknowledge identical duplicate receipts. Permission, conflict, quota and configuration holds require review. Production Firebase was never accessed.

The optional `--commission` path requires an independently approved plan containing a destination-pinned binding for the same acquisition, project, location, sender, reporter, existing ledger path and explicit enabled flag. The existing Commission verifies the environment before workers start. The local dashboard uses the unpinned local registration. Live cloud operation uses the approved Firebase viewer build and separate commissioned database. No local backlog is uploaded automatically.

## Demonstrate an emergency safely

In a separate, explicitly synthetic session use the [interactive emulator procedure](fg3-firebase-integration.md#start-from-powershell). To automatically exercise login, critical alert, service interruption, recovery and incident closure, run this command from the repository root.

```powershell
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --fg3
```

No hardware stimulus or live Firebase account is needed.

## Historical deployment evidence

Both original station identities matched the protected plan. The owner confirmed the earlier hardware concerns resolved. Reused the verified release 01 binaries, registration and fixture. No firmware rebuild, partition change, full erase or new full-flash dump was required.

| Device or stage | Verified evidence |
|---|---|
| ESP-M | Previously deployed MainUnit, 908,944 bytes, verified app and seven protected ranges, ESP-NOW ready on channel 1. [Earlier gateway evidence](section1-hardware-integration.md) |
| ESP1 initial state | ESP32-D0WD-V3 rev 3.1, 4 MiB. Only PHY calibration differed from the protected reference. Valid lengths and CRCs, no existing FG3 namespace. Current calibration preserved in a separate DPAPI snapshot. |
| InitialEnroll | The first compressed ROM write matched the payload but changed the padding and five following app0 sectors. Stopped before enrollment. With explicit owner authorization, restored 0x5A000–0x5FFFF uncompressed from the approved final sector and original five sectors. All 306,400 bytes, SHA-256, padding and seven protected ranges then matched. [Espressif's tests document over-erasure with this combination](https://github.com/espressif/esptool/blob/master/test/test_esptool.py). |
| Enrollment | Checked board identity and the independent pin, credential and floor. One isolated transfer at 115200, exact FG3 WAIT and FG3 STORED. Temporary plaintext inputs removed. Protected readback verified the credential, completion marker, floor 0 and inverse, and unchanged unrelated NVS records. Never rerun enrollment or restore a prior NVS snapshot. |
| Room1 | Uncompressed app0 write at 0x10000 through 0xF1FFF. All 924,208 application bytes, SHA-256 and erased padding passed. Bootloader, partition table, enrolled NVS, OTA selection, app0 tail, second slot and data/coredump digests matched. No provisioning fallback. Left in ROM for power-down. |
