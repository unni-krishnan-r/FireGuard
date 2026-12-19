# Regression record

On the original uncommitted Phase 2 checkout all **496** cases passed before further source edits. After hardening **525** distinct cases passed, a net increase of 28 Python cases and one browser-clock unit case. No final suite failure or skip was reported. Test passes include assertions that verify safe refusal. Experiments with unfavorable system behavior are recorded separately.

| Lane | Before | Final | Final wall time |
|---|---:|---:|---:|
| Python discovery | [449](results/baseline/python.json) | [477](results/final/python.json) | 232.646 s |
| Extended continuity | [16](results/baseline/continuity.json) | [16](results/final/continuity.json) | 227.718 s |
| Node dashboard, status and commissioning | [16](results/baseline/web.json) | [17](results/final/web.json) | 0.259 s |
| Dashboard and loopback emulator cases | [11+2+1+1](results/baseline/web.json) | [11+2+1+1](results/final/web.json) | 132.558 s including browser |
| **Total** | **496** | **525** | Lanes overlapped. |

The final [web commands](results/final/web.json) returned zero for pip check, npm dependency validation, TypeScript, Vite production build, local operational-rules smoke and protected browser checks. Both emulator lanes released ports. Two operational and four dashboard listener checks were recorded. The three-file focused Python run passed 65 cases and overlaps discovery. The new deterministic and randomized harnesses are outside the count.

## ESP32

[Compiler results](results/firmware.json) use the existing Arduino ESP32 core 3.3.0, 240 MHz, 4 MB flash, default partition, PSRAM disabled, synthetic bindings in copied sketches, local libraries and compiler. Clang C++17 syntax and compile-time assertions passed. Both builds exited zero. Each emitted the installed core's legacy touch API warning. No flashing or discovery step. Source copy digests matched. Binary hashes were recorded before disposing of this run's 87,962,725-byte scratch tree.

| Target | Flash B | Static RAM B | Change from Phase 2 | Wall time |
|---|---:|---:|---|---:|
| Room1 | 923,115 | 43,636 | +148 flash, +16 RAM | 82.41 s |
| MainUnit | 908,779 | 43,564 | unchanged | 99.36 s |

The offline build cannot establish runtime stack headroom, flash endurance, RF timings or actuator behavior.

## Historical comparisons and exceptions

- [Original and first-loss sweeps](results/history/scenarios.json) each had zero misses over 130 predecessor positions. They confirmed 1,300 and 1,170 readings respectively. All 16,200 paired uninterrupted decisions matched. The primary requirement assumes receipt and timely valid proof.
- [Replay](results/history/replay.json) reproduced 140,546 arrivals, 96,596 verifications, 21,721 critical occurrences and 250 unresolved bodies. [Transport](results/history/transport.json), [state and cut exploration](results/history/bounds.json) and [SQLite crashes](results/history/crashes.json) passed their model checks. The 480 histories overlap transport. Do not add those arrival counts.
- An initial audit equality check failed because the earlier [final replay JSON](../restart_phase2/results/final/replay.json) lacks the later historical-proof rejection counter. The checked-in harness includes that injection. The comparison now verifies all shared counts against the earlier file and the complete dictionary including 1,824 rejections against [proof replay](../restart_phase2/results/proof_replay/replay.json). The [result](results/audit.json) also matches the corrected transport lane and independent ordinal predictions. No old result was edited.
- The [strict freshness witness](results/boundary.json) deliberately records FAIL. Known ambiguity held, while an invisible intervening restart permitted an incident split. [Sensitivity loss and quota overload](LONG_DURATION_VALIDATION.md) are also release findings. No green test count supersedes them.
- Clock correction protects the active page only. CLI version-only shutdown did not reproduce the controller's authenticated assertion. No live replay of that command was attempted.
- Git whitespace checking passed with line-ending conversion notices for the Windows working tree. No content normalization, staging, commit or push was performed.
