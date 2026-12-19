# Offline regression report

**496 distinct passing tests.** The 478 existing cases and 18 FG3 cases passed. No skipped case or failed final command was reported. Exploratory trials, repeated runs, compiler checks, operational-rules smoke and browser checks are outside this count.

| Suite | Passes | Wall seconds | Record |
|---|---:|---:|---|
| Python discovery in `detection-engine/tests` | 449 | 199.859 | [Final discovery](results/final/python.json) |
| Extended `tools/check_continuity.py` | 16 | 164.144 | [Continuity](results/continuity.json) |
| Dashboard, status and commissioning Node tests | 16 | 0.193 | [Web](results/web_final.json) |
| Loopback first run, bound v2, offline and restart | 11 + 2 + 1 + 1 | 109.089 including browser | [Emulator suite](results/web_final.json) |

The final dashboard run verified local listener addresses four times and released the test ports. Operational policy checks ran separately against the local emulator with two listener verifications in 6.207 s. Dependencies, TypeScript and Vite passed. This uses demo-only synthetic emulator identities, empty SDK homes, local packages and temporary state. No live project, CLI account, service account, IAM change or cloud write was needed. The dashboard test validates the protected interface. FG3 remote publishing remains disabled.

**Build and firmware.** The [offline compiler run](results/firmware.json) used the existing ESP32 Dev Module configuration, Arduino core 3.3.0, synthetic registration headers and local libraries. Both copied sketches matched the working sources by SHA-256. Both builds returned zero, each with the pre-existing core legacy touch warning. Clang C++17 syntax and compile-time assertions passed. The output sizes below are configuration-specific static measurements.

| Sketch | Flash B | Change from Day 3 G | Static RAM B | Change | Wall seconds |
|---|---:|---:|---:|---:|---:|
| MainUnit | 908,779 | +5,560 | 43,564 | +160 | 55.67 |
| Room1 | 922,967 | +1,900 | 43,620 | +80 | 70.49 |

For run identification the disposable MainUnit binary had SHA-256 `50d285670bd18a00b0e31bfd4b8e8171780b647df242c94ecc24c92ef4df8512` and Room1 had `b0ee1ba5beba604a6bfecd4626e71eca24e85d26d5df4eedfba8adc273d497af`. They were discarded with the temporary build trees. No runtime-on-board results were collected.

## Deviations, failed attempts and recovery

- The initial web run and diagnostics reached 11+2 emulator passes, then timed out at the isolated Chrome startup. Chrome reported that the data directory was treated as default. The final runner confines the browser to a new temporary user-data directory and restores standard Windows directory discovery only for that Chrome process. SDK processes still use empty homes. Only the disposable copy's browser launch environment and temporary path changed. Browser assertions and tracked test sources are unchanged. [Initial](results/web.json), [retry](results/web_retry.json), [diagnostics](results/web_diagnostic.json), [separate home](results/web_isolated.json), [passing run](results/web_final.json).
- An initial storm expected four clean recovery readings after long constant channels. Existing stuck-channel rules correctly blocked that clearance. The final harness retains that arm and separately checks natural small variations. No threshold or expected production safety rule changed.
- The first transport summary added the receiver's retired classification to the simulator's actual retired count under one counter. Independent reconstruction exposed this. [Superseded summary](results/transport.json) is retained solely for audit. Use [final transport](results/final/transport.json), which separates 141,070 true earlier-boot arrivals and 124,133 classified retired. The 11 independent aggregate comparisons now match. No change to packet scheduling, acceptance code or seed ranges.
- An earlier [446-test run](results/python.json) preceded evidence-count protection and three final tests. The final discovery count supersedes it. The final [process cuts](results/final/crashes.json) and [engine benchmark](results/final/scenarios.json) supersede preliminary versions under `results/`. Extended continuity and web tests cover the pre-existing lanes. The last change affected only the FG3 store and its direct tests.
- The parent checked every deliberate child exit (91–95) against its expected persistence boundary. No operational process was interrupted.

## Performance interpretation

The [paired three-hour profile](results/final/scenarios.json) compared rule snapshots and advice on 16,200 interleaved readings with 36 incidents and 16,350 local outbox rows per arm. A pinned hybrid model ran in both. The baseline path includes decode and process. FG3 totals include frame parsing, evidence classification, SQLite, proof parsing and processing. Synthetic responder execution, the wait for a response, logging output, console rendering and RF are excluded. Timing is observational on the shared workstation, with other work running.

| Host operation | P50 ms | P95 ms | P99 ms | Maximum ms |
|---|---:|---:|---:|---:|
| Existing durable path | 0.646 | 0.915 | 2.365 | 7.188 |
| FG3 durable path | 0.747 | 1.098 | 3.522 | 11.849 |
| FG3 critical indication and first commit | 0.420 | 0.633 | 1.671 | 6.030 |

Database plus sampled WAL sizes were 23,916,336 B and 24,113,040 B respectively. FG3 reopened in 0.486 s. The scenario driver used 38.03 CPU seconds over 51.29 wall seconds and peaked at 61.98 MiB. The 3,600-seed transport run used four workers, 53.17 worker CPU seconds over 14.49 wall seconds, with the largest worker peaking at 43.77 MiB. These are host-process measurements, excluding aggregate child-process memory. P99 rose by 1.157 ms locally. A real exchange adds network and scheduler delay.
