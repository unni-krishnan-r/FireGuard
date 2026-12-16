# Main Unit | Offline readiness and proposed standalone check

16 December 2026 · D3-T03 · Design only. Physical work remains on hold.
Owner reports the ESP32 Main Unit is available and the RoomNode is absent.

## Local evidence

No original or sanitized project sketch was found in the workspace, Git
history or the entry lists of the eight local backup/release ZIPs. The exact
module, flash, PSRAM, USB options, board FQBN, required core, libraries and
build flags cannot be inferred from the installed tools.

The CLI was bundled under the per-user Arduino IDE resources, outside PATH.
Version checks and local package inspection returned

~~~text
arduino-cli  Version: 1.5.1 Commit: 01f3d4f2b Date: 2026-06-05T10:22:12Z
xtensa-esp-elf-g++.exe (crosstool-NG esp-14.2.0_20241119) 14.2.0
esp32:esp32 installed core directory 3.3.0
esp32-arduino-libs idf-release_v5.5-b66b5448-v1
~~~

Xtensa and RISC-V compiler files were present under tools build 2411.
The installed classic ESP32 esp_now.h declares these callback types

~~~cpp
typedef void (*esp_now_recv_cb_t)(const esp_now_recv_info_t * esp_now_info, const uint8_t *data, int data_len);
typedef void (*esp_now_send_cb_t)(const esp_now_send_info_t *tx_info, esp_now_send_status_t status);
~~~

These are local comparison targets only. No project compiler invocation,
build output or warning count exists. No port discovery or communication
was attempted. The firmware audit still needs both sketches, shared headers,
sanitized configuration, dependency versions and confirmed targets. Once
available, hash the originals, review a separate sanitized copy and compare
packet size, offsets, ABI, length checks, callbacks, peers, channel and
sequence handling. Compare actual DATA formatting and missing values with
the [Python contract](contract.md). The reported 40 bytes remain unverified.
For a later offline build use the verified FQBN, a fresh output directory and
all warnings. Stop on missing packages. No automatic installation or upload.

## Separate diagnostic sketch proposal

Use a new, separately named sketch and artifact with a fixed lab-only build
identifier. Include no operational firmware, credentials, radio initialization,
alarm GPIO control, network client, detector or switch into operational mode.
Generate deterministic synthetic numbers only. Each run emits a synthetic
start marker, ten numbered frames at a nominal two-second cadence and a
synthetic end marker, then stops emitting. All lines use the FGDIAG1 prefix
and SYNTHETIC literal. Example test vector at the provisional 115200 baud

~~~text
FGDIAG1,SYNTHETIC,run01,7,25.0,55.0,320,1850
~~~

Fields after the tag and provenance are run ID, ordinal, simulated Celsius,
RH percent and two raw simulated counts. Use no production room identifier,
DATA prefix or real incident vocabulary. Keep lines ASCII, LF-terminated and
under 128 bytes. Reject unexpected prefixes, field counts, run IDs or missing
provenance in the dedicated capture tool. Never translate on a live route.
The regression suite confirms that the exact example becomes DIAGNOSTIC
with no reading in the current decoder. This cannot validate a future sketch.

## Proposed procedure for later approval only

1. Require controller and qualified hardware clearance under the existing
   [readiness hold](firmware-readiness.md). Confirm board identity, known
   original image and recovery path. No overwrite of the owner's original
   firmware. If a separate diagnostic target or approved non-overwriting
   method is unavailable, stay with software vectors only.
2. Review the diagnostic source and build hash independently. Verify isolation
   from radios, alarm outputs, live ingestion, dashboard, backend and all
   notifications. Use a dedicated offline capture location with no forwarding.
3. After separate authorization, the supervisor controls any physical setup.
   Record board, core, sketch digest, approved serial settings and run ID.
   Collect the bounded start-to-end transcript using the isolated lab reader.
   Do not connect a RoomNode or use an operational receiver.
4. Require exactly ten deterministic frames, ordinals 1–10 in order, matching
   run IDs, both markers and no extra telemetry. Record observed intervals
   and compare against a tolerance agreed before the run. Check a saved copy
   offline for zero accepted operational readings, incidents and deliveries.
5. Stop on any unexpected output, reset, sound, heating, unidentified equipment
   or loss of isolation. Mark the run incomplete, preserve its local transcript
   and return to the supervisor for review. Record final state and evidence.

This check would cover diagnostic serial formatting and timing only. Actual
Gateway reception, ESP-NOW, physical sensors, calibration and alarm behavior
require separate verification.
