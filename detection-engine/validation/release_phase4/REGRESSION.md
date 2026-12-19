# Regression and build record

The original 525 count was reproduced before edits on the inherited working tree. All counted groups ran again after corrections. Extra focused runs, compiler checks and emulator infrastructure assertions are excluded from totals.

| Group | Entry | Final | Entry / final wall seconds |
|---|---:|---:|---:|
| Python test directory | [477](results/entry/python.json) | [552](results/final/python.json) | 225.665 / 298.066 |
| Independent continuity tool | [16](results/entry/continuity.json) | [16](results/final/continuity.json) | 188.199 / 233.267 |
| Dashboard, status and commissioning Node tests | [17](results/entry/web.json) | [19](results/final/web.json) | 0.185 / 0.440 |
| Local emulator and browser groups | 11 + 2 + 1 + 1 | 11 + 2 + 1 + 1 | 121.887 / 131.162 |
| **Passing total** | **525** | **602** | All counted commands exited 0 |

Installed Python dependencies, local npm inventory, TypeScript and Vite build passed. Operational rules emulator passed separately in 10.125 s on the final run. The rules and dashboard runners checked two and four loopback ports respectively and reported release. The `ports_released` field is inapplicable on commands with no loopback checks. Emulator results cannot establish real permissions, project settings or production cost.

## Test changes and discrepancies

- [21 incident checks](../../tests/test_phase4_incident.py) cover each witness, repeated opens, confirmation boundary, gap, missingness, bad time, hold, seals and incompatible telemetry policy.
- [20 reference checks](../../tests/test_phase4_references.py), [13 sensor checks](../../tests/test_phase4_sensors.py) and [21 delivery checks](../../tests/test_phase4_delivery.py) add the remaining 54 Python cases. [Two dashboard cases](../../tests/dashboard_status.test.mjs) cover caution and ambiguity.
- An intermediate compatibility run passed 64 of 65. One [earlier assertion](../../tests/test_release_phase3.py) expected instant close on the fourth eligible reading following reconciliation. It now requires an active provisional peak at q14 and corroborated close at q15. The earlier file is preserved in [entry sources](entry_sources.zip). The stronger constraint applies to FG3. This is a deliberate lifecycle change.
- Intermediate delivery tests required updated assumptions about lookahead. The separate review then found and corrected actual independent-room starvation. Earlier harness failures also exposed an incomplete old-reader fixture tree, a hybrid tuple extraction error and a training input that did not establish exactly 15 admitted samples before the cut. The corrected lab uses varying qualified readings spaced 2.1 s apart and verifies the precondition. These failed launches contribute no successful cases. Final [migration](results/recheck/migration_v5/persistence.json) and [profile](results/checkpoint_profile.json) runs passed.

## Firmware

[Recorded build values and hashes](results/firmware.json) came from the [offline compiler wrapper](../restart_phase2/firmware.ps1), synthetic binding headers, Arduino CLI 1.5.1 and installed ESP32 core 3.3.0. Clang C++17 syntax and static assertions passed. Both sketches were compiled again after review. The earlier interrupted build is excluded from acceptance. The installed core emitted a legacy touch driver warning on both targets.

| Target | Flash bytes | Static RAM bytes | Flash change from [Phase 3](../release_phase3/results/firmware.json) | Seconds |
|---|---:|---:|---:|---:|
| Room1 | 923,151 | 43,636 | +36 | 86.03 |
| MainUnit | 908,779 | 43,564 | 0 | 83.26 |

Both copied sketch digests matched the working files. RAM usage was unchanged. Static checks include independent DHT field acceptance and latched warm-up through timer rollover. Neither runtime heap nor RF, sensors, NVS, outputs or boot behavior were exercised on a device. Only compiler scratch from these builds was removed.
