# FireGuard Day 4 final software checkpoint

23 December 2026 · Local working tree on `main` at `0a473861107294fcdf58a0a51bcb2ecb5fd7f525`

**Offline result — PASS. Physical verification pending.** No reproducible regression required another code change. The seven incoming files were retained. This checkpoint adds documentation only. Preserve the working tree including untracked files. HEAD alone does not contain the corrections.

## Change audit

Compared with HEAD using `git status --short --branch`, `git diff --stat`, `git diff` and direct review of both untracked files. The incoming tracked diff was **5 files, 52 insertions and 18 deletions**. Each change serves the validation scope.

| Path from repository root | Incoming diff | Reason to retain and boundary checked |
|---|---:|---|
| `firmware/Room1/Room1.ino` | +3 −8 | Set shared 11 dB attenuation before first ADC attachment. Both channels use that setting. No change to pins, averaging, warm-up, thresholds, proof or startup storage policy. The former core default matched this setting, so the physical zero remains unexplained. |
| `src/receipts.ts` | +6 −2 | Accept the engine's requalifying state without dropping the listener window. Pending recovery requires RECOVERING health and an active incident. Identifier, severity, checksum, room, acquisition and transport checks remain. No authority to decide clearance. |
| `detection-engine/tests/fg3_dashboard.test.mjs` | +13 | Checks the active critical ID, caution and room isolation, and rejects malformed recovery combinations. |
| `detection-engine/tests/fg3_checks.py` | +22 −6 | Exercises a zero rail and another restart while offline. Added samples account for the 17 to 21 sample change. Confirms the original incident and peak during requalification. Synthetic session and emulator checks remain mandatory. |
| `detection-engine/tests/dashboard_browser.mjs` | +8 −2 | Avoids collision with 8443 for automated FG3 only, asserts loopback and checks the exact three gas cells. No operational viewer configuration change. |
| `detection-engine/tests/test_fg3_observations.py` | new, 118 lines | Ten cases cover ADC setup, signed field limits, SQLite reopen, nuisance and ramp, silence, optical corroboration and guarded recovery. The setup assertion is a source check. The compiled image was checked independently below. |
| [Independent validation report](independent-validation-2026-12-23.md) | new, 139 lines | Preserves original commands, failed attempts, fixes and hardware limits. Its 678-test run preceded two added cases. Its Git status is the entry state for this checkpoint. |

## Room1 build and compatibility

Rebuilt a byte-identical sketch copy with the [prior offline compile recipe](independent-validation-2026-12-23.md#commands-and-actual-results), using ESP32 core 3.3.0, 4 MiB default partitioning and `-Wl,--wrap=nvs_flash_init`. This run additionally included a synthetic EnrollmentPin header with dummy digest, station ending 01, peer ending 04, room B9-F1-R1 and floor 42 with inverse. A compile-time `fg3::matches` assertion passed. No real registration, operational key or device was required.

- **Source and image.** Sketch SHA-256 `0e3a00f509c92c5734ff9688073096f628e9dcb7fd476264a8304a7f404bf9a9`. Compiler reported 924,831 program bytes and 43,684 static RAM bytes. The actual app binary has ESP image magic 0xE9, 924,976 bytes and SHA-256 `7cbaee2bb97a93902e7f8ffee64b846804ed37165506caf5a3e8691096ff9b6d`. Test artifacts are under ignored `detection-engine/generated/day4-check-f434f59c-bb6c-427a-a917-71b8b71d03f9/build`. **Never deploy this fixture.**
- **Partition check.** Parsed the generated partition binary and compared it with the CSV. NVS occupies 0x9000–0xDFFF, OTA metadata 0xE000–0xFFFF, app0 0x10000–0x14FFFF and app1 starts at 0x150000. The app binary placed at app0 would end at 0xF1D2F inclusive, leaving 385,744 bytes. This calculation uses the file length, not the compiler's program usage number.
- **NVS startup.** Inspected `Room1.ino.elf` using Xtensa objdump with `-d --disassemble=initArduino`, `-d --disassemble=__wrap_nvs_flash_init` and `-t -C`. Calls at 0x400D7500 and 0x400D7536 both target the wrapper at 0x400D3524. The wrapper uses an indirect call. The ELF data word at 0x3FFBDB84 resolves to the retained real initializer at 0x400E243C. The core erase branch is still compiled. The [guard](../../firmware/libraries/FireGuardCommon/src/NvsGuard.cpp) maps failures to generic failure and latches them, preventing the specific format-triggering returns on this path.
- **Enrollment and authentication.** No enrollment greeting or completion prompt in the app binary. RoomProof reserve and MAC symbols are present. The existing station and peer check, completion marker, key fingerprint, generation increment with readback, signed frame and timely proof checks are unchanged. Normal authorized boot advances the generation. Never restore an old floor. Static and simulated checks cannot attest installed NVS contents, private identity, RF behavior or physical flash integrity.

## Supervised hardware checklist

For a separately authorized session with a qualified operator. Record operator, date, installed versions, room and outcomes privately. Keep cloud publishing and external alerts disabled. No fire, smoke or combustible gas challenge.

- [ ] **Establish the baseline.** Confirm board identities and matching gateway, registration, selected slot, independent generation record, power history and recoverable backups. Preserve the existing checkpoint and sidecars. Stop on any mismatch, suspected damage or unresolved evidence. Capture the current image's ambient behavior before changing firmware when possible.
- [ ] **Trace MQ-2.** With power removed check AO versus DO, common ground, supply, conditioning and continuity to GPIO34. Verify full-range protection against the [ESP32 limits](https://documentation.espressif.com/esp32_datasheet_en.pdf). Never apply 5 V directly. After clearance compare heater supply, AO and GPIO34 voltages with simultaneous authenticated raw readings. Low AO suggests an upstream fault, low pin voltage alone suggests conditioning or wiring, and an in-range pin with persistent zero calls for ADC bench investigation.
- [ ] **Gate any deployment.** Require separate approval, the exact private build with existing pin and peer, matching discovery-capable MainUnit, verified app0 selection, partition map, ELF guard checks and image hash. Never use this synthetic image, a merged image or InitialEnroll. Use only the approved application-only procedure. Verify readback and protected regions before normal startup. Do not erase or roll back NVS. Reconcile each subsequent boot reservation independently.
- [ ] **Collect ambient evidence.** Follow the [local receiver procedure](direct-integration.md) with one receiver and the corresponding checkpoint. Respect actual sensor conditioning ([Winsen specifies over 48 hours under standard test conditions](https://www.winsen-sensor.com/sensors/combustible-sensor/mq2.html)) separately from the 600 s firmware exclusion. Log at least five consecutive fresh verified samples, sequence, UTC, proof timing, all channels, faults, severity and room. Match receiver to dashboard by source time. Zero or 4095 is a saturated rail even if counted as a full sample. Check silence at 6 and 14 seconds and verified recovery under supervised link interruption.
- [ ] **Characterize optical response.** Verify conditioned AO on GPIO35. Record repeated ambient, shielded and approved non-flame reference readings under controlled lighting and fixed geometry. Check direction, repeatability, saturation and return to baseline. Keep polarity UNKNOWN until independently reviewed. If approved, plan a compatible checkpoint migration before changing polarity. Stop on ambiguous response or inconsistent identity.

Preserve evidence and stop on unsafe heat, odor, power instability, authentication holds, unexpected memory changes or disagreement between displays. No automated all-clear or deployment acceptance follows from these checks.

## Final regression record

From the repository root in PowerShell, using installed dependencies and disposable test stores.

```powershell
$env:FG3_CXX='C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\x86_64-linux-android24-clang++.cmd'
node --experimental-strip-types --test detection-engine/tests/*.test.mjs
.\node_modules\.bin\tsc.cmd --noEmit
& $env:FG3_CXX -std=c++17 -Wall -Wextra -fsyntax-only -I firmware/libraries/FireGuardCommon/src firmware/tests/channel_checks.cpp firmware/tests/host_checks.cpp firmware/tests/enrollment_checks.cpp
Set-Location detection-engine
.\.venv\Scripts\python.exe -B -m pytest -q --tb=short -p no:cacheprovider tests
```

| Check | Checkpoint result |
|---|---|
| Complete Python discovery on corrected sources | 680 passed in 203.98 s, no failures or skips |
| Node | 23 passed, zero skipped |
| TypeScript and three C++17 static checks | Exit 0 |
| Arduino CLI compile and binary inspection | Passed with synthetic enrollment metadata |
| Git whitespace check | Exit 0 with Windows line-ending notices |

The full Python count includes the ten observation cases. The separate RTDB and Firestore/browser scenarios were reviewed from the preceding validation, not counted as fresh runs. That evidence recorded three relay passes and 34 unique Firestore emulator receipts across restart with a single incident ID. No physical testing, serial access, operational credential changes, production publication, notification, commit or push occurred.

## Handoff

The next phase is supervised ambient diagnosis. Open issues include the physical MQ-2 zero, optical polarity, exact deployed firmware pairing, power-cycle and RF behavior. Keep unattended clearance blocked pending review of plausible sensor freezes, unseen restarts, blackout gaps and repeated incidents. Queue growth, disk capacity, quota and production access still require separate acceptance before continuous export.

The only checkpoint edits are the progress entry in `detection-engine/README.md` and this report. Final working tree relative to HEAD has six tracked modifications and three untracked files, with nothing staged.

```text
## main...origin/main
 M detection-engine/README.md
 M detection-engine/tests/dashboard_browser.mjs
 M detection-engine/tests/fg3_checks.py
 M detection-engine/tests/fg3_dashboard.test.mjs
 M firmware/Room1/Room1.ino
 M src/receipts.ts
?? detection-engine/docs/day4-final-checkpoint.md
?? detection-engine/docs/independent-validation-2026-12-23.md
?? detection-engine/tests/test_fg3_observations.py
```
