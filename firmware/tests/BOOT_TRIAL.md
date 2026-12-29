# H4.21 restart experiment · Offline only

This document records the earlier fixture. See the [H4.22 handoff](../../detection-engine/docs/H4.22_HANDOFF.md) for the bounded commissioned witness and paired build. All fixture binaries remain unsuitable for installation.

**Do not flash either fixture.** Both sketches were built with `FIREGUARD_BOOT_TRIAL=1` and disposable identifiers. The Room1 pin has no usable key digest. The gateway has an invalid TLS root and a reserved `.invalid` endpoint. The fixture context is a placeholder. Neither file is a commissioned release. No installed sketch, enrollment, receiver policy or live database rule was updated.

## Evidence from 27 December 2026

The offline build used cached ESP32 Arduino 3.3.0, Xtensa 2411, ESP-IDF libraries v5.5-b66b5448-v1, 4 MB default partitions and the existing NVS initialization wrapper. The application images are under `firmware/build/trial-p0wvx0ac` in the local workspace. Each ELF had two calls to the NVS wrapper. The staged sketch hashes matched the repository sketches.

| Fixture application | Program space | Static RAM | Binary bytes | SHA-256 |
|---|---:|---:|---:|---|
| `fixture-rma1157b/build/Room1.ino.bin` | 925,615 | 43,828 | 925,760 | `980b976e319662d57bada0349c6159d5c2d56245a07edd0b18df4fac418ba16b` |
| `fixture-csa248nu/build/MainUnit.ino.bin` | 1,064,275 | 45,744 | 1,064,416 | `955133f6abe5a0c484a9ed6a1877084c28bd202e774abca0350513d44b9d1139` |

For a fresh reproduction, run `detection-engine\.venv\Scripts\python.exe -B firmware/tests/offline_trial.py` at the repository root. Supply its printed directory as the first argument on a second invocation, followed by `Room1 MainUnit`. The tool reads cached package indexes, checks archive hashes, extracts to a new directory and invokes only the compiler and disassembler. It uses no operational configuration. New builds can have different hashes.

## Protocol and limits

The [firmware state machine](../libraries/FireGuardCommon/src/BootTrial.h) and [synthetic witness](../../detection-engine/src/detection_engine/boot_trial.py) use separate signed message types with FG3-sized envelopes. ESP-M checks peer and room and relays opaque messages. Authentication remains end-to-end.

1. Room1 verifies its enrollment, key pin and prior NVS floor. The H message includes that floor and complement, the binding context and a random boot ID. The witness requires the exact previously proved floor and an unused boot ID. It records a single pending ticket before returning A. Retrying the same request returns the same ticket.
2. A must authenticate the H reference. The node rechecks the prior floor, commits only its successor, reopens storage and checks both words. It sends R with the ticket, new floor and boot ID. C must reference that R and the same ticket. A final readback gates telemetry.
3. The receiver permits only the matching generation and boot to enter a fresh FG3 challenge. The existing one-second proof deadline and sealed receiver commit remain mandatory. A readback alone never marks coverage. Before the trial returns a new authorization, its optional independent Firestore emulator witness checks a keyed commitment and conditionally writes against the previous document version.
4. A changed boot while armed, lost or inconsistent state, uncertain commit, counter gap or disagreement between stores requires a hold. Restoring both local databases cannot restore the independent emulator document. The stores are separate and a crash between commits may require supervised reconciliation.

The compiled state machine was exercised as WebAssembly against the Python wire transcript, with simulated storage faults. A disposable RTDB sibling path tested exchange direction and authenticated routing. The original FG3 path denied the trial request. The remote witness was tested in the Firestore emulator. These are separate integration tests. No physical restart, device attestation, production network latency or fire coverage was established.

**Deployment boundary.** A MAC proves access to the room key. It cannot prove that the board ran the intended firmware or that retained flash was never restored. The lab ledger is not a trusted production counter. Unattended physical advancement still needs an independently protected witness and hardware-backed boot and counter assurances, a reviewed exclusive receiver handoff and authorized testing. Keep the installed generation hold. See the [consolidated deployment procedure](../../simulation/README.md).
