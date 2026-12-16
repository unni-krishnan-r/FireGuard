# FIREGUARD_DAY_3_BATCH_H_REPORT

16 December 2026 · D3-T11 · Offline controller review

## Executive summary

**371 local tests and 13 explicit integration tests passed.** All 359 protected cases remain. The official Firebase Admin SDK created and reconciled immutable emulator receipts. The detection engine stays at 0.2.0rc1 on Python 3.13.14 with the same SQLite schema, event keys, rule authority, ML policy, two-second inputs and 75,000-row demonstration preset.

## Windows Security finding and decision

The blocked file was cygrpc.cp313-win_amd64.pyd. Code Integrity event hashes identified grpcio 1.86.1 and 1.82.3. Both prevented Firebase Admin Firestore import before any RPC. The current CPython 3.13 x64 wheel for **grpcio 1.83.1** loads with Windows protections intact. All 61 package files matched PyPI. The component remains unsigned. Package integrity is verified against PyPI, publisher identity is unconfirmed. Keep this version for isolated testing. No transport, Python, security policy or provider change is required. The Admin factory has no REST selector. A separate official REST integration would need approval and independent verification.

See [installation commands, compatibility and exact hashes](firebase-emulator-setup.md). No Windows Firewall permissions granted or requested by the implementation. Canceling the prompt did not prevent local operation. Every observed emulator TCP listener used 127.0.0.1. All services stopped and the configured ports were released.

## Delivery and security

- Project-local Firebase CLI 15.40.0, JS SDK 13.5.1, Microsoft JDK 25.0.5.1+2, Firestore emulator 1.22.0 and CLI Auth emulator. The existing venv contains Admin 7.8.0, Firestore 2.34.3 and matched gRPC packages 1.83.1. pip check, full npm tree and Vite build passed.
- demo-fireguard-local only. Physical sources, unexpected destinations and explicit credential paths are rejected. Anonymous SDK credentials and separate synthetic/replay paths isolate the tests.
- A bounded worker handles one serialized event at a time. The SQLite owner alone validates the receipt and changes pending state. The worker pauses on outages, invalid configuration and local budget exhaustion. Explicit resume or a reviewed restart is needed. The attempt counter does not measure project quota.
- Exact retransmission succeeded after simulated ACK loss and receiver restart with explicit export/import. Changed content under the same key preserved the first document and retained the conflicting local row. A wrong ACK could not delete the sender event. All 11 original receipts matched after reconnect.
- Real emulator client checks verified scoped operator reads, anonymous and unauthorized denial, isolated replay and denied client writes. The privileged Admin writer bypasses client rules.

[Implementation details and limits](firestore-delivery-integration.md) · [Exact test commands, timing, failures and warning history](firebase-integration-testing.md)

## Files and Git state

Branch main at `be00629798043190222220ef0034cf659b8f257e`. No commit, push or staged change. Relative to HEAD the tracked diff including inherited work is 9 files, +11,442/-1,792. Earlier work in gateway.py, test_day3_contract.py and the C01 changes in delivery.py is preserved, as are previous untracked deliverables.

| Batch H paths | Purpose |
|---|---|
| .gitignore, package.json, package-lock.json | Local CLI/client dependencies and emulator output exclusions |
| firebase.json, firestore.rules | Loopback services and read-only scoped client rules |
| detection-engine/pyproject.toml, detection-engine/requirements.lock | Optional integration dependencies and tested resolved versions |
| detection-engine/src/detection_engine/delivery.py, runtime.py | Shared selection/completion and opt-in owner polling |
| detection-engine/src/detection_engine/background.py, firestore_emulator.py | Worker, delivery budget and Admin adapter |
| detection-engine/tests/test_background.py, firebase_checks.py, firebase_rules.mjs | Isolated worker, SDK and client tests |
| detection-engine/tools/check_firebase.py | Listener checks, outage, export/import, restart and shutdown |
| detection-engine/docs/day3-batch-h.md, firebase-emulator-setup.md, firestore-delivery-integration.md, firebase-integration-testing.md | Controller deliverables |

Plain git diff --check flags carriage returns in both npm JSON files, which were already CRLF in HEAD. The CRLF-aware check passes. Git also warns about future LF-to-CRLF normalization on several Python/manifest files. No repository settings were changed.

## Open items and owner assistance

No owner action is needed to repeat the verified local tests on this machine. Do not approve inbound access or unblock native files. Future environments must independently accept the reviewed SDK wheel. No live routing, real account, paid service, firmware operation, hardware test or emergency notification occurred.

The full-outbox failure is still open. A stalled worker or exhausted budget can leave a full checkpoint transaction unable to persist a critical event and stop acquisition. A worker that finishes after shutdown cannot confirm local deletion. Emulator export/import does not guarantee production persistence. Production session binding, quota coordination across restarts, IAM and causal incident projection remain outside this batch.

**Recommended next task** — review an isolated local persistence design and fault-test plan for a full outbox during a critical transition. Require controller approval before changing transaction boundaries. Keep live Firebase disabled.

Stopped for Main Project Controller review.
