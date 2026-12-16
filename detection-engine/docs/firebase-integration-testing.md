# D3-T11 | Test evidence

16 December 2026 · Windows x64, CPython 3.13.14. [Setup, versions and gRPC investigation](firebase-emulator-setup.md). Synthetic inputs and local emulator accounts only. No physical boards or live Firebase resources.

## Reproduction and counts

Use separate PowerShell sessions from the repository root.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_background.py
~~~

~~~powershell
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py
~~~

~~~powershell
npm.cmd ls --all > $null
if($LASTEXITCODE){exit $LASTEXITCODE}
npm.cmd run build -- --outDir detection-engine/generated/firebase/web-check
exit $LASTEXITCODE
~~~

| Check | Passed | Failures | Time |
|---|---:|---:|---:|
| Protected suite after integration, before adding new cases | 359 | 0 | 56.45 s |
| New worker subset on its own | 12 | 0 | 1.24 s |
| Final default suite with grpcio 1.83.1 | 371 | 0 | 34.61 s |
| First emulator phase including JS rules | 11 | 0 | 1.87 s |
| Intentional outage phase | 1 | 0 | 0.92 s |
| Imported restart phase | 1 | 0 | 1.45 s |

**384 distinct tests passed** across the final default and explicit suites. The first two rows overlap the default suite. The emulator runner selects mutually exclusive phases from one 13-test file. Deselections in each phase are intentional. No final pytest warnings. Emulator orchestration took 14.43 s including startup, export, import and shutdown. The JS client checks run inside one pytest case.

## What was verified

- [Background tests](../tests/test_background.py) hold one synthetic receiver call open while 12 readings pass through the runtime. Eleven additional readings commit before that call returns. A 30 ms shutdown wait returns within the one-second test bound. After the late response and restart, the complete original ordered SQL rows still match. A fresh worker drains them. Other tests cover budget 0 and 2, invalid limits, missing/wrong ACKs, a stale attempt and a thrown adapter error. The artificial delay is a controlled test double.
- [SDK integration](../tests/firebase_checks.py) performs a real Admin create, exact repeat, lost local ACK, different valid payload at the original coordinate, original receipt preservation, retained dead row and a wrong-key worker result after successful commit. Cross-mode dispatch, physical input and six unsafe environment variants are rejected.
- [JavaScript SDK client](../tests/firebase_rules.mjs) contacts the real local Auth and Firestore emulators. Unauthenticated read/write, ungranted user read and grant mutation, cross-stream and cross-lane reads, grant reads and operator create/overwrite/delete attempts fail. A test operator reads the permitted original body from the server. Admin creates the disposable user and scoped grant outside client rules. Credentials are generated temporarily and passed by stdin.
- [Runner](../tools/check_firebase.py) exports the first suite, stops both services and verifies ports released. With the services absent, the SDK reports unavailable or deadline and leaves all keys, bytes and checksums pending with zero dead. A new process imports the export and reopens the same SQLite checkpoint. The first receipt is recognized as a duplicate. The worker drains all 11 events from eight synthetic readings and verifies every original body and checksum by server read. Final pending and dead counts are zero.
- All observed TCP listeners of the emulator processes were on 127.0.0.1 before and after each online phase, including dynamic ports. Final configured test ports were released. Canceling the Windows Firewall prompt caused no observed loopback failure. No network exception was requested.

Export/import explicitly retained the emulator data. A fresh emulator without the export can lose receipts. These tests do not establish production durability, quota accounting, hardware timing or live IAM behavior.

## Troubleshooting and warnings

The first worker fixtures used integer DHT fields and caused seven failures. Changing test inputs to the specified one-decimal CSV and checking decoder success resolved them. Production parsing stayed unchanged. The first SDK collection failed under Application Control. See the [verified file hashes](firebase-emulator-setup.md). The intermediate gRPC 1.78.0 trial emitted future-minimum warnings. The final 1.83.1 selection passed without those warnings.

pip check and npm ls --all succeeded. npm reported transitive deprecations including node-domexception, json-ptr, glob and uuid. pip advertised a newer release. Vite built 2,903 modules in 5.00 seconds with a 773.95 kB JS chunk warning. The emulator's Netty dependency warned about deprecated sun.misc.Unsafe use. CLI reported SIGINT during intentional Firestore shutdown and exited successfully. No security-control changes or dependency audit fixes were applied.
