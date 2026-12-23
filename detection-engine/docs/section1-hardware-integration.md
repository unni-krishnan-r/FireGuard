# FireGuard Section 1 · Physical integration handoff

22 December 2026, IST · **Historical handoff, superseded by the [direct integration report](direct-integration.md).**

The owner subsequently confirmed the hardware issues resolved and both original boards unchanged. ESP1 enrollment and Room1 deployment are complete. Do not repeat the provisioning steps below. The following sections preserve the earlier observations.

The owner reported heat, odor or visible damage in response to the ESP1 safety check. The specific symptom and cause are unconfirmed. Keep ESP1 disconnected from USB, power and sensors pending qualified inspection and clearance of the board, supply and wiring. Do not power it for a diagnostic trial. See [electrical safety guidance](https://www.electricalsafetyfirst.org.uk/safety-advice/home-and-people/house-maintenance/fire-prevention-tips/). A replacement board requires a new verified identity and matching registration, credential assignment and builds.

## Evidence and current status

Windows last booted at 11:55:02. At 13:17 only Bluetooth ports were present. At 13:36 the Silicon Labs CP210x on COM7 (VID 10C4, PID EA60) enumerated normally after connection. The earlier 0xFF packet and no-data synchronization failures did not recur. The cause of those failures remains unknown.

| Milestone | What was established |
|---|---|
| ESP-M | ROM station identity matched both the protected record and the plan repeatedly. ESP32-D0WD-V3 rev 3.1, expected security flags and stable 4 MiB flash ID. MainUnit release 01 programmed and verified. ESP-NOW initialized on channel 1. |
| ESP1 | The prior offline checks matched the protected assignment, credential, pin and initial floor. No physical identity check, NVS inspection, InitialEnroll write, credential transfer or Room1 deployment during this run. |
| Sensors | Temperature, humidity, gas ADC and flame ADC are all **unavailable**. There was no physical sensor test. |
| Detection | **0 of 5** authenticated physical observations. The real gateway and receiver demonstrated absent-node detection and persistence. Proof timing, sender recovery, valid measurements and sensor-based detection remain unverified. |

## Physical deployment and receiver evidence

- The historical 40-fragment reconstruction had 459,363 differences from MainUnit starting at `0x7BC00`. This was the pre-recovery state. There is no need to repeat the gateway upload.
- Used esptool 5.0.0 at 115200 with standard automatic ROM entry and RAM stub. Before programming, the first 64 KiB matched the private predeployment reference byte for byte. One compressed application-only write at `0x10000` completed. Built-in verification passed. Reading back the affected sectors confirmed SHA-256 and byte equality for all 908,944 application bytes plus 368 bytes of erased padding.
- Seven device-side range digests matched the reference before and after programming. These covered the bootloader, partition table, NVS, OTA selection, untouched app0 tail, app1 and remaining data/coredump region. No full-flash erase or full-device readback.
- Controlled reset at approximately 13:40:47 IST. Serial showed gateway startup at +0.32 s, ready at +0.40 s, waiting for RoomNodes and ESP-NOW initialized by +0.41 s on attempt 1. At +5.32 s and +10.32 s, `ready=1 channel_target=1 queued=0 rejected=0 bad=0 unknown=0 mismatch=0 overflow=0`. This establishes gateway readiness only.
- With ESP1 absent, the local FG3 runtime reported `B1-F1-R101` as STALE at +6.278 s and OFFLINE at +14.329 s relative to receiver startup. Severity remained UNKNOWN. Reopening SQLite retained OFFLINE and two queued health events, with zero verified cursors. The port was released. The private diagnostic file is `%LOCALAPPDATA%\FireGuard\private\C3D-ESP1\working\gateway-only-c63f27bc97db\absence.sqlite`. Keep it separate from the future first-acquisition checkpoint.

## Earlier offline preparation

Both original 4 MiB backups and the separate ESP-M predeployment snapshot passed encrypted and recovered-byte hash checks in memory. All three saved images showed app0 at `0x10000`, size `0x140000`, OTA sequences 1 and 0, and no application magic at the start of slot 1. The plan and escrow file checksums matched. No credentials, historical evidence, firmware source or cloud resources were changed.

The three release application and ELF hashes matched the private manifests. All three staged sketches matched the working tree. The manifests record two guarded initialization calls each. Reuse only `%LOCALAPPDATA%\FireGuard\private\C3D-ESP1\release-01\build-NAME\NAME.ino.bin`.

| Application | Bytes | App0 sector range, inclusive |
|---|---:|---|
| MainUnit | 908,944 | `0x10000–0xEDFFF` |
| InitialEnroll | 306,400 | `0x10000–0x5AFFF` |
| Room1 | 924,208 | `0x10000–0xF1FFF` |

## Next supervised steps after ESP1 clearance

1. **Resume at ESP1.** Confirm inspection clearance for the original bare board and a known-good supply and cable. Disconnect ESP-M before attaching ESP1. Stop on heat, noise, odor, damage or power instability. Follow [Espressif troubleshooting](https://docs.espressif.com/projects/esptool/en/latest/esp32/troubleshooting.html).
2. **Establish ROM communication.** Use the installed esptool 5.0.0 at 115200 with bounded attempts. If auto-reset fails on an enumerated board, hold BOOT, tap and release EN, then release BOOT for [manual ROM entry](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/boot-mode-selection.html). Compare the station MAC privately with the protected record and plan. Require repeatable identification, ESP32-D0WD-V3 rev 3.1, 4 MiB, expected security flags, selected app0 and matching protected boundaries. Keep private output off transcripts.
3. **Protect flash boundaries.** Use the approved ESP1 procedure and only the named app0 images. Compare protected ranges to the correct board baseline before and after each step. Stop on unexpected changes or an ambiguous transfer.
4. **ESP1 enrollment.** Keep ESP1 unpowered until the prior unusual sound and electrical safety concern in [initial enrollment](initial_enrollment.md) are resolved. Disconnect ESP-M and use only the isolated bare ESP1. Recheck identity, layout, security, ledger, backup and actual namespace absence. Install and verify InitialEnroll only in app0. The trusted operator must pre-open a clean isolated binary port at 115200 8N1, no flow control, bounded read and write timeouts of 0.25 seconds or less, control lines stable. Use `section1_fixture.EnrollmentFixture(port)` with `prepare_initial.transfer_once` following the private release custody procedure. The adapter opens no port and initiates no reset. It accepts limited boot chatter and an exact greeting, permits one transfer and requires the exact completion acknowledgement. The transfer is plaintext. No monitors or logging. On any ambiguous outcome stop and reconcile, never resend.
5. **Remove provisioning.** Verify the NVS completion marker, credential fingerprint, floor and inverse privately. Preserve the post-enrollment NVS baseline. Replace InitialEnroll with the longer approved Room1 image in the same slot. Verify the exact image, absence of provisioning prompts from both slots, unchanged second slot, protected regions and post-enrollment NVS. Power down before the first Room1 boot. Do not restore superseded NVS.

## Wiring after electrical clearance

Work with power removed. Verify actual module pin labels, supply polarity, current capacity, common sensor ground with ESP1 and absence of shorts. Use one independent regulated supply for ESP1. The gateway uses laptop USB. Never backfeed a board from two sources. Confirm the actual board matches the [Espressif power guidance](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html).

| Sensor | Room1 assignment and checks |
|---|---|
| DHT22 | DATA to GPIO27. Use a 3.3 V-compatible sensor and pull DATA up to 3.3 V, typically 10 kΩ if absent. Verify module pin order and any onboard pull-up against [DHT wiring guidance](https://learn.adafruit.com/dht/connecting-to-a-dhtxx-sensor). |
| MQ-2 | Conditioned AO to GPIO34. Verify the module's heater supply separately. Firmware suppresses gas for the first 600 seconds after initialization. The [Winsen MQ-2 specification](https://www.winsen-sensor.com/sensors/combustible-sensor/mq2.html) calls for over 48 hours of preheat under standard test conditions. Establish the actual sensor's conditioning history before interpreting values. |
| Flame | Conditioned AO to GPIO35. Leave DO disconnected. The receiver retains unknown polarity until independently established. Report raw ADC and degraded health as applicable. |

Verify the maximum possible analog output and conditioning before connecting either AO. Never apply a 5 V signal directly. Stay within the [ESP32 electrical and ADC limits](https://documentation.espressif.com/esp32_datasheet_en.pdf) across the full output range. Do not rely on a single ambient measurement or ADC attenuation for protection. No flame, gas or smoke challenge.

## Exact local startup

In PowerShell under the same trusted Windows profile, these checks open no ports and create no database.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard\detection-engine'
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -B -m detection_engine ports
& $py -B tools\section1_capture.py
```

After both deployments, identity verification and electrical checks, connect only the verified ESP-M to the laptop. Keep ESP1 off until the receiver reports a connected serial link. The following first-run command assumes a confirmed first reservation from floor 0. A changed generation history requires reconciliation first.

```powershell
$gatewayPort = Read-Host 'Confirmed ESP-M COM port'
& $py -B tools\section1_capture.py --verified-gateway-port $gatewayPort --generation 1
```

Power ESP1 independently. The 15-minute local run uses the existing registered FG3 runtime, 115200 baud, 250 ms serial timeout, no automatic reconnect and full telemetry. The encrypted host copies load in memory. No Firebase or raw serial recorder is enabled. The dedicated database is `%LOCALAPPDATA%\FireGuard\private\C3D-ESP1\working\section1-fg3.sqlite`. Keep all checkpoint files private. Preserve the highest reservation independently. A CP210x check cannot substitute for the preceding physical identity check.

Review the printed UTC commit timestamps, room, generation, advancing sequence, proof round trip within one second, sensor values, faults, severity and incident. Require five consecutive complete samples after warm-up. Review health and sensor plausibility separately. The normal end verifies the persisted cursor and outstanding count by reopening the checkpoint. On interruption preserve the database and investigate before resuming. Supply the independently reconciled generation and continuing elapsed origin including downtime, strictly above the previous room clock.

```powershell
$generation = Read-Host 'Reconciled expected generation'
$origin = Read-Host 'Continuing elapsed seconds including outage'
& $py -B tools\section1_capture.py --verified-gateway-port $gatewayPort --generation $generation --resume-origin $origin
```

After the initial evidence, test loss safely by powering ESP1 down while the gateway remains connected. Expect stale and offline states near 6 and 14 seconds. Perform any wiring changes only while unpowered. For a missing-channel test remove the DHT sensor safely and maintain the proper data pull-up. Floating analog inputs can produce plausible ADC counts. Reconcile each new boot and reservation before restarting capture. Reconnect with power removed and repeat warm-up and verification. Do not interpret missing data as a safe condition.

## Offline verification

The protected receiver preflight passed with no port open. **93 offline tests passed**, including 12 new cases for the one-use fixture, rejection paths, synthetic proof timing, missing gas, silence, generation mismatch, database reopen and refusal to replace a checkpoint. Neither adapter has been qualified on physical hardware.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard\detection-engine'
$env:FG3_CXX = 'C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\x86_64-linux-android24-clang++.cmd'
.\.venv\Scripts\python.exe -B -m pytest -q --tb=short -p no:cacheprovider tests/test_section1.py tests/test_prepare_initial.py tests/test_restart.py tests/test_phase4_incident.py tests/test_phase4_sensors.py
```

New files are this report, `tools/section1_capture.py`, `tools/section1_fixture.py` and `tests/test_section1.py`. Existing work, credentials, firmware and historical evidence were preserved.
