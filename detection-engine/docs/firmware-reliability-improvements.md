# D3-T09 | Firmware reliability improvements

16 December 2026 · Offline evidence only. Working sources live in [firmware](../../firmware). Do not deploy these test builds.

## Design and operating changes

The laptop owns Internet access. USB serial is the only upstream path from the Main Unit. Both ESP32s use the station interface on fixed channel 1, the original Room1 and fallback setting. There is no router join, 15-second association wait, router-following channel change, reconnect loop, IP service or SSID/IP/RSSI report. The Wi-Fi radio remains necessary. Both endpoints must share the selected channel. Interference and actual channel stability require later measurements. [Espressif's ESP-NOW guide](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32/api-reference/network/esp_now.html) describes the channel constraint and short receive callback pattern.

- The shared local FireGuardCommon headers provide the native layout, registration, counters, retry policy and radio setup. No new external library. A valid configuration enables setup. Missing or invalid configuration reports an error and disables radio and node sampling.
- Use a private, ignored LocalConfig.h beside each configured sketch. MainUnit expects `static constexpr Binding registry[]` with one to three unique pairs of RoomNode station address (six bytes) and assigned room (16-byte array). Room1 expects one `static constexpr Binding gatewayPeer` with the **destination** Main Unit station address and its own assigned room. See [registration](room-session-registration.md). Reject zero or multicast addresses and duplicate senders or labels. Keep real mappings, generated binaries and serial captures private. The committed source needs no credentials.
- The Main Unit checks non-null data and exact length before copying, then requires a known source and matching, zero-padded room. This is an allowlist. Address spoofing remains possible and peer encryption is off. No authenticity or delivery guarantee follows from a transmit submission.
- The receive callback uses a zero-wait FreeRTOS queue send. The loop drains 20 available slots and copies the cumulative counters under the same lock used by the callback. Every five seconds a configured Gateway reports readiness, target, queued, rejected (bad + unknown + mismatch) and overflow. A full queue loses that reading and increments overflow separately. Counts are volatile per boot. Diagnostics omit addresses, assigned labels, networks and credentials. DATA still includes the required room.
- Each boot allows five total initialization attempts, first immediately and subsequent attempts at least 5,000 ms apart by unsigned start time. Queue allocation precedes callback registration. Both sketches set and check the channel, report failure stages, deinitialize on callback/peer failure and report ready only after registration. The five-second check reports target/observed channel or unexpected association. Faults consume the remaining recovery budget. A node also recognizes missing peer or uninitialized ESP-NOW submission errors. After exhaustion an operator must investigate before restart. On a configured node, local sampling and CSV continue through radio outages. There is no radio backlog.

## Compatibility and preservation

At 115200 baud the single shared format is `DATA,%s,%lu,%.1f,%.1f,%d,%d\n` (room, sequence, temperature, humidity, gas, flame after the prefix). Sequence starts at 1 and wraps as uint32. The two-second schedule, GPIO 27 DHT22, 35 flame analog, disabled 32 digital, 34 MQ-2, ten-sample 12-bit averaging, 600,000 ms warm-up, paired NaN and unavailable ADC -1 remain. No inference about polarity or calibration. The 40-byte, four-byte aligned structure asserts room[16], uint32 seq, float temp/hum, signed int gas/flame and uint32 ms at offsets 0/16/20/24/28/32/36. CSV omits ms and sender identity. Both final ESP32 compilations enforced these assertions.

SHA-256 checked against [Batch F](firmware-compatibility-audit.md) before and after, relative to detection-engine. No original edited or used for these builds.

| Original | SHA-256 |
|---|---|
| secrets/firmware-originals/Room1/Room1.ino | `07ea7a6722462d92f7b8a99d11f069a15e2e6f4591796c50de36ea3a560774ad` |
| secrets/firmware-originals/main_unit.ino/main_unit.ino.ino | `431ebd85f1dcebf02f15ecfc634cf0e9c20590958502fca8a95dc573b40d95e0` |

## Final offline verification

Same [toolchain and baseline](firmware-build-verification.md) as F, Arduino CLI 1.5.1, ESP32 Dev Module core 3.3.0, 4 MB QIO, DHT 1.4.7, Adafruit Unified Sensor 1.1.15. The deltas compare against F's sanitized original builds. These figures depend on configuration and are static allocations.

| Target | Exit | Wall time | Flash / 1,310,720 | Flash delta | RAM / 327,680 | RAM delta | RAM left |
|---|---:|---:|---:|---:|---:|---:|---:|
| MainUnit | 0 | 62.998 s | 903,219 (68%) | +304 | 43,404 (13%) | +16 | 284,276 |
| Room1 | 0 | 67.433 s | 921,067 (70%) | -164 | 43,540 (13%) | +16 | 284,140 |

Each emitted one installed-core legacy touch API warning at driver/touch_sensor.h:13 (-Wcpp), also present in F. No sketch warnings. PowerShell can label native stderr NativeCommandError. Both CLI exits were zero. Final copies matched working sketch hashes and both compiler dependency lists included LocalConfig.h. Logs and artifacts remain in ignored generated/d03g-final. Earlier trial builds were superseded after making the policies testable at compile time.

### Reproduction

PowerShell from repository root, in separate sessions. Preparation uses only disposable synthetic bindings, never verified room assignments. Start with a fresh output path and the Batch F offline.yaml (updater.enable_notification false). Keep all generated material out of version control.

~~~powershell
Set-Location detection-engine
$ErrorActionPreference='Stop'
$work=Join-Path (Get-Location) 'generated\d03g-final'
New-Item -ItemType Directory -Path $work | Out-Null
Copy-Item -LiteralPath 'generated\d03f-offline\offline.yaml' -Destination $work
foreach($name in 'MainUnit','Room1'){
 New-Item -ItemType Directory -Path "$work\$name" | Out-Null
 Copy-Item -LiteralPath "..\firmware\$name\$name.ino" -Destination "$work\$name"
}
Set-Content -LiteralPath "$work\MainUnit\LocalConfig.h" -Encoding ascii -Value 'static constexpr Binding registry[] = {{{2,0,0,0,0,1},"B9-F1-R1"},{{2,0,0,0,0,2},"B9-F1-R2"},{{2,0,0,0,0,3},"B9-F1-R3"}};'
Set-Content -LiteralPath "$work\Room1\LocalConfig.h" -Encoding ascii -Value 'static constexpr Binding gatewayPeer = {{2,0,0,0,0,4},"B9-F1-R1"};'
~~~

~~~powershell
Set-Location detection-engine
$cli="$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
$work=Join-Path (Get-Location) 'generated\d03g-final'
$fqbn='esp32:esp32:esp32:UploadSpeed=921600,CPUFreq=240,FlashFreq=80,FlashMode=qio,FlashSize=4M,PartitionScheme=default,DebugLevel=none,PSRAM=disabled,LoopCore=1,EventsCore=1,EraseFlash=none,JTAGAdapter=default,ZigbeeMode=default'
$libs='D:\Final Year\Project Development\Ardruno\libraries'
$shared= (Resolve-Path '..\firmware\libraries\FireGuardCommon').Path
foreach($name in 'MainUnit','Room1'){
    $start=Get-Date
    $name
    & $cli compile --config-file "$work\offline.yaml" --fqbn $fqbn --library $shared --libraries $libs --warnings all --jobs 4 --build-path "$work\build-$name" "$work\$name" *> "$work\$name.log"
    $rc=$LASTEXITCODE
    "exit $rc seconds $(((Get-Date)-$start).TotalSeconds)"
    Get-Content "$work\$name.log" | Select-String 'warning:|error:|Sketch uses|Global variables|Error during build|not found|not installed' | Select-Object -First 12 | ForEach-Object Line
    if($rc){exit $rc}
}
~~~

### Portable checks

The original standalone test approach encountered missing Windows SDK headers and Windows Application Control blocked execution of a trial binary. No policy was changed. The final [test](../../firmware/tests/host_checks.cpp) instead uses C++17 static assertions on the same production header. Installed Clang with its bundled x86-64 Android headers, exit 0, no warnings. No executable required.

~~~powershell
$clang='C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\clang++.exe'
& $clang --target=x86_64-linux-android24 -std=c++17 -Wall -Wextra -Ifirmware/libraries/FireGuardCommon/src -fsyntax-only firmware/tests/host_checks.cpp
exit $LASTEXITCODE
~~~

Compile-time evaluation covered 1–3 bindings, invalid counts, zero/multicast/duplicate addresses, duplicate labels, malformed fields, mismatched and unknown senders, valid enqueue, simulated queue full, counter separation, timer wrap, retry exhaustion, recovery and later loss. The raw length guard, FreeRTOS scheduling, diagnostic print timing and ESP-IDF calls were compiled and reviewed only. Actual radio, sensors, USB timings and power-cycle behavior remain unverified.

Existing synthetic serial and Gateway capacity tests together passed 31/31 in 23.41 s with no warnings.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_firmware_serial.py tests/test_gateway_capacity.py
~~~

An additional in-memory check extracted the final format literals and passed with exit 0. Python formatted synthetic inputs. It verified RX classification, missing values and rollover without executing target printf.

~~~powershell
Set-Location detection-engine
@'
from pathlib import Path
import json, re
from detection_engine.contract import Source, Kind, Quality
from detection_engine.stream import ingest
src = Path("../firmware")
header = (src/"libraries/FireGuardCommon/src/FireGuardCommon.h").read_text()
fmt = json.loads(re.search(r'DATA_FORMAT\[\] = (".*");', header).group(1))
assert fmt == "DATA,%s,%lu,%.1f,%.1f,%d,%d\n"
for name in ("MainUnit", "Room1"):
    sketch = (src/name/(name + ".ino")).read_text()
    assert "Serial.printf(DATA_FORMAT," in sketch and "Serial.begin(115200)" in sketch
diag = json.loads(re.search(r'Serial.printf\(("\[RX\].*"),', (src/"MainUnit/MainUnit.ino").read_text()).group(1))
lines = [fmt % ("B9-F9-R1",4294967295,24.5,55.5,-1,4095),diag % (1,1,1,6,4,1,1,1),fmt % ("B9-F9-R1",0,float("nan"),float("nan"),0,-1)]
a,d,b = ingest(Source("batch-g-format", True), [line.encode("ascii") for line in lines])
assert a.kind == b.kind == Kind.ACCEPTED and d.kind == Kind.DIAGNOSTIC
assert a.reading.seq == 4294967295 and b.continuity == "rollover"
assert [m.value for m in a.reading.measurements] == [24.5,55.5,None,4095]
assert [m.value for m in b.reading.measurements] == [None,None,0,None]
print("Synthetic DATA / RX / rollover passed")
'@ | .\.venv\Scripts\python.exe -B -
exit $LASTEXITCODE
~~~
