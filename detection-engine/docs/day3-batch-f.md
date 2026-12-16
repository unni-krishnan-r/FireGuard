# FIREGUARD_DAY_3_BATCH_F_REPORT

16 December 2026 · D3-T07 and D3-T08 · Awaiting controller review

## 1. Executive summary

Both tasks completed in order. The Gateway now supports an opt-in 75,000-row
demonstration preset without changing the 10,000-row general default.
Both three-hour synthetic workloads processed every scheduled reading.
Two sanitized firmware builds succeeded with matching 40-byte layouts.
All **359 Python tests passed**. No physical operation, firmware upload,
cloud provisioning, external message, dependency installation or Git commit.

## 2. Gateway configuration

[Gateway changes](../src/detection_engine/gateway.py) add --outbox-limit
and --demo-preset. The preset selects telemetry_every=1 and outbox_limit=75000.
The ordinary default remains 10000 with periodic telemetry disabled. Before
capture, check free disk on the database and optional recording volumes,
existing pending and dead rows, remaining slots, expected room count and
duration. An insufficient plan stops before acquisition. Reports include
observed generation, estimated offline time and warnings even when periodic
console display is disabled. [Configuration, assumptions and usage](gateway-capacity-configuration.md).

## 3. Critical incident protection

Prevent known shortfalls at startup and warn before exhaustion. The current
transaction can still roll back an entire critical group if insufficient
slots remain. The runtime stops, logs the rejected commit and any recording
is incomplete. Preserve the original input for explicit replay. Neither the
existing recorder nor reserved slots guarantee continued detection. Separate
durable local state from cloud backlog only after a reviewed recovery design.
No reservation, telemetry deletion or persistence change was introduced.

## 4. Capacity acceptance

Three rooms, 180 logical minutes, two-second schedule and injected serial
source. Both runs used the actual capture loop with no physical port.

| Profile | Readings | Generated | Mock accepted | Pending | Dead |
|---|---:|---:|---:|---:|---:|
| Mixed | 16,200 | 16,284 | 64 | 16,220 | 0 |
| Repeated sensor loss | 16,200 | 48,420 | 64 | 48,356 | 0 |

All telemetry and envelope identities were accounted for. The post-capture
mock drain explains the 64 accepted events. Three active mixed incidents
survived reopening. Tests cover invalid flags, low disk, duration and room
bounds, warning behavior, rejected critical groups and retained dead rows.
Three Day 2 database copies passed unchanged SQL-dump and source-hash checks
in 0.028 s. Their queues were empty. Nonempty queues were tested separately.
[New capacity tests](../tests/test_gateway_capacity.py).

## 5. Firmware compatibility matrix

| Area | Finding |
|---|---|
| Board and SDK | Prior Arduino metadata agrees on ESP32 Dev Module, core 3.3.0. Both sanitized sketches compile. Physical board configuration remains unverified. |
| Packet | Both sides 40 bytes, four-byte alignment, offsets 0/16/20/24/28/32/36. Native ABI, no version field. |
| ESP-NOW | IDF 5 receive callback compiles. Fixed node channel and fallback match. Associated Gateway can change channel. |
| Reliability | No sender binding at receive, no queue overflow counter and no Gateway retry of failed radio initialization. |
| Serial | 115200, LF, seven DATA tokens and one decimal for temperature and humidity. Node milliseconds and device identity omitted. |
| Sensors | Paired DHT22 NaNs, ten-minute MQ-2 warm-up, -1 missing ADC, 0–4095 raw range. Actual flame polarity and calibration unknown. |
| Sequence | First reading 1, uint32 rollover to 0. Gaps and possible reset are inferred. Reboot cannot be uniquely identified. |

See [original-source audit](firmware-compatibility-audit.md) for preserved
hashes, source locations, field offsets and compatibility limitations.

## 6. Compilation

CLI 1.5.1, esp32:esp32:esp32 target with saved options. Both builds used
installed tools and libraries. Original hashes matched before and after.
[Build verification](firmware-build-verification.md) includes the complete
FQBN, exact PowerShell commands, dependency versions and sanitized hashes.

| Target | Result | Program bytes | Static RAM bytes | Seconds |
|---|---|---:|---:|---:|
| Main Unit | Exit 0 | 902,915 (68%) | 43,388 (13%) | 51.252 |
| RoomNode | Exit 0 | 921,231 (70%) | 43,524 (13%) | 57.189 |

Each compilation emitted one legacy touch-driver deprecation warning from
the installed ESP32 core and zero compiler errors. Do not flash these
sanitized verification binaries. They contain synthetic configuration.

## 7. Decoder verification

[15 new tests](../tests/test_firmware_serial.py) passed using [source-derived
synthetic fixtures](../tests/fixtures/firmware_serial.json). They cover
measurements, missing or disabled sensors, ADC and DHT limits, warm-up,
rollover, possible reboot, gaps, duplicates, two rooms, malformed lines,
fragmentation and interleaved debug output. No physical capture was used.

## 8. Standalone Main Unit preparation

The [later supervised procedure](firmware-compatibility-audit.md#standalone-main-unit-procedure-for-later-review-only)
uses the existing boot diagnostics and Arduino IDE Serial Monitor only after
separate approval. Require an isolated environment, known installed image,
redaction, explicit stop conditions, no operational notifications and no
unexpected DATA. No RoomNode reception can be verified that way.

## 9. Regression verification

Run each line separately from the repository root in PowerShell.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s tests/test_gateway_capacity.py tests/test_offline_capacity.py tests/test_sessions.py
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_gateway_capacity.py tests/test_offline_capacity.py tests/test_sessions.py
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_firmware_serial.py
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

| Run | Passed | Duration |
|---|---:|---:|
| Baseline | 328 | 10.91 s |
| Initial Gateway subset | 37 | 23.88 s |
| Gateway subset after adding duration/room checks | 38 | 24.10 s |
| Firmware-derived subset | 15 | 0.03 s |
| Full suite | 359 | 33.18 s |

All pytest runs exited 0. No pytest warnings, failures or skips reported.
The first focused run displayed expected invalid-argument diagnostics
under -s. The 31 additional tests are 16 Gateway and 15 firmware cases.

## 10. Files and Git

Batch F changed src/detection_engine/gateway.py (+135/-6) and added
tests/test_gateway_capacity.py, tests/test_firmware_serial.py,
tests/fixtures/firmware_serial.json, this report and the other three
linked Batch F documents. The two original sketches remain ignored.
Sanitized build inputs and local compiler output remain under ignored
generated/d03f-offline. Treat that directory as local verification material.

Branch main at be00629798043190222220ef0034cf659b8f257e. Tracked working
diff including existing Batch C edits is 210 insertions and 10 deletions
across three files. Existing untracked C–E work preserved. No whitespace
errors. Git warned about eventual LF-to-CRLF conversion on the three edited
files. Nothing staged, committed or pushed.

## 11. Remaining blockers

No physical validation of channel agreement, sender identity, sensor quality,
polarity, receive buffering, real power loss or sensor timing. Overflow can
still halt detection. The adverse backlog exceeds one modeled Spark quota
day. Cloud delivery and nonblocking recovery remain future work.

## 12. Owner assistance

Confirm physical module and flash configuration, approved room and device
assignments, and the intended channel policy without sharing credentials.
Obtain qualified clearance for the unresolved RoomNode issue and separately
authorize any Main Unit observation. No powered check was performed.

## 13. Recommended next task

Approve a focused offline Gateway reliability review and test plan covering
sender-to-room validation, queue drop counters, channel mismatch indication
and bounded ESP-NOW initialization recovery. Work only on sanitized copies
after approval. Keep all 359 tests. Stop here for controller review.
