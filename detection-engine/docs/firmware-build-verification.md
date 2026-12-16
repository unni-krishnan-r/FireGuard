# D3-T08 | Sanitized offline firmware builds

16 December 2026 · Both compilations returned 0. No upload, monitor,
serial discovery, physical operation, package installation or firmware edits
to the originals. These are disposable verification builds. **Do not flash
or distribute them.**

## Target evidence

The owner's Main Unit description is ESP32-WROOM-32. The local Arduino
sketch caches contained build.options.json entries for both Room1.ino.cpp
and main_unit.ino.ino.cpp. Their #line references identify the corresponding
sketch names and both metadata files specify the exact same FQBN below.
The installed boards.txt identifies esp32 as ESP32 Dev Module. This is
evidence for the previous compilation target. Flash capacity, specific
physical carrier, pinouts, PSRAM and actual revisions still require owner
confirmation before any physical use.

- Arduino CLI 1.5.1 (01f3d4f2b) bundled with Arduino IDE.
- Espressif esp32:esp32 core 3.3.0, esp32-arduino-libs
  idf-release_v5.5-b66b5448-v1, Xtensa GCC 14.2.0.
- Both targets used bundled WiFi 3.3.0, Network and ESP-IDF ESP-NOW and
  Wi-Fi headers. Main Unit also uses the IDF version header and FreeRTOS
  queue APIs. Room1 requires DHT sensor library 1.4.7 and Adafruit Unified
  Sensor 1.1.15, found in the relocated owner's Arduino libraries directory.
  Both appeared in the Room1 build tree. No additional dependency needed.
- Recorded profile selects 240 MHz CPU, 4 MB flash configuration, 80 MHz
  QIO, default partition scheme and disabled PSRAM. The FQBN upload speed
  parameter was inherited only. It is distinct from serial telemetry baud.

## Preservation and sanitization

See [source hashes and audit](firmware-compatibility-audit.md). Each
workspace original matched the Batch E SHA-256 before and after the builds.
Only sanitized files under the ignored generated/d03f-offline folder were
passed to the compiler. The separate pre-existing sanitized variant was not
used. For these exact source versions, comments were stripped, the network
name, password and Gateway label replaced by OFFLINE_PLACEHOLDER, and the
RoomNode peer bytes and room label replaced by synthetic values. Neither
original was placed in an Arduino build folder. Literal substitution changes
binary content and size, so all numbers below apply to these copies only.

The following checks were appended to each sanitized sketch. They do not
execute on a device.

~~~cpp
#include <stddef.h>
static_assert(alignof(Reading)==4 && sizeof(Reading)==40, "size and alignment");
static_assert(sizeof(float)==4 && sizeof(int)==4 && sizeof(uint32_t)==4, "widths");
static_assert(offsetof(Reading,room)==0 && offsetof(Reading,seq)==16, "room and seq");
static_assert(offsetof(Reading,temp)==20 && offsetof(Reading,hum)==24, "DHT");
static_assert(offsetof(Reading,gas)==28 && offsetof(Reading,flame)==32, "ADC");
static_assert(offsetof(Reading,ms)==36, "millis");
~~~

| Sanitized input | SHA-256 |
|---|---|
| MainUnit/MainUnit.ino | `350bbc914a0f9bd2cf04bfc19d091fd62178cda772e3215488575979c5337038` |
| Room1/Room1.ino | `5a2f428dd91964cda9a6dd85afda65a4b4b27a83a807b68f344517a6143c6097` |

## Exact compilation commands

PowerShell from the repository root. Local offline.yaml contained only
the updater setting enable_notification set to false under updater.
No package update, remote library resolution request, upload or port option
was issued. The paths are workstation-specific. This command assumes the
two reviewed, hash-checked sanitized files are present.

~~~powershell
Set-Location detection-engine
$cli="$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
$work=Join-Path (Get-Location) 'generated\d03f-offline'
$fqbn='esp32:esp32:esp32:UploadSpeed=921600,CPUFreq=240,FlashFreq=80,FlashMode=qio,FlashSize=4M,PartitionScheme=default,DebugLevel=none,PSRAM=disabled,LoopCore=1,EventsCore=1,EraseFlash=none,JTAGAdapter=default,ZigbeeMode=default'
$libs='D:\Final Year\Project Development\Ardruno\libraries'
foreach($name in 'MainUnit','Room1'){
    $start=Get-Date
    $name
    & $cli compile --config-file "$work\offline.yaml" --fqbn $fqbn --libraries $libs --warnings all --jobs 4 --build-path "$work\build-$name" "$work\$name" *> "$work\$name.log"
    $rc=$LASTEXITCODE
    "exit $rc seconds $(((Get-Date)-$start).TotalSeconds)"
    Get-Content "$work\$name.log" | Select-String 'warning:|error:|Sketch uses|Global variables|Error during build|not found|not installed' | Select-Object -First 25 | ForEach-Object Line
}
~~~

Both return codes were captured separately. Local diagnostic logs are
MainUnit.log and Room1.log in the ignored work directory. Keep local build
paths and artifacts private.

## Results

| Sanitized target | Exit | Wall s | Flash bytes | Program limit | Global RAM bytes | Remaining RAM bytes |
|---|---:|---:|---:|---:|---:|---:|
| MainUnit | 0 | 51.252 | 902,915 (68%) | 1,310,720 | 43,388 (13%) | 284,292 |
| Room1 | 0 | 57.189 | 921,231 (70%) | 1,310,720 | 43,524 (13%) | 284,156 |

Both builds linked ELF and application BIN artifacts locally. The RAM
budget reported by the compiler was 327,680 bytes. It does not measure
peak runtime heap, task stacks, radio buffers or queue use.

One warning per target with --warnings all. The installed core's
esp32-hal-touch.c includes driver/touch_sensor.h, which emits a legacy
touch API deprecation warning at line 13 and recommends driver/touch_sens.h.
PowerShell labels the redirected stderr stream NativeCommandError. Both
compiler exits were zero. No sketch-level error or warning was found.
No warning was suppressed. No package or core change is proposed on this
evidence alone.

This confirms ABI and SDK compilation for the recorded target. It cannot
establish physical board identity, operational connectivity, sensor polarity,
receiver performance, correctness of credentials or radio delivery.
