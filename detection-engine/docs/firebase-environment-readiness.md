# D3-T10 | Firebase environment and delivery readiness

16 December 2026 · Firestore Standard, Spark. **Emulator work is blocked on approved dependencies.** No installation, authentication, provisioning, network delivery or emulator startup was attempted. The following plan uses the existing laptop and official SDKs. No hosted application server.

## Local environment

Checked command discovery, node and npm versions, Java release metadata, repository package/lock files and module locations, user npm modules, Firebase emulator cache, repository Firebase configuration and the detection-engine virtual environment's Python distribution metadata. Results concern this workspace and discoverable tools. No secrets or accounts were inspected.

| Prerequisite | Observed | Decision |
|---|---|---|
| Node.js and npm | v24.13.0 and 11.6.2 | Available. Node 24 satisfies the [CLI package engines](https://github.com/firebase/firebase-tools/blob/master/package.json). |
| Firebase CLI | No firebase command or project package | Add firebase-tools as a local dev dependency after approval. [CLI guide](https://firebase.google.com/docs/cli). |
| Java | java and javac absent on PATH, JAVA_HOME unset. Unity has a private 17.0.21 runtime. | Leave Unity unchanged. The [general setup page](https://firebase.google.com/docs/emulator-suite/install_and_configure) lists JDK 11+, the [Firestore guide](https://firebase.google.com/docs/emulator-suite/connect_firestore) flags 21, and the [current CLI source](https://github.com/firebase/firebase-tools/blob/master/src/emulator/commandUtils.ts) enforces at least 21 and targets 25. Choose standalone JDK 25 and recheck the exact CLI release at install. |
| Admin Python | Python 3.13.14. firebase-admin, google-cloud-firestore and google-api-core absent | Interpreter meets [Admin requirements](https://firebase.google.com/docs/admin/setup). Dependency resolution and imports untested. |
| Web SDK | No firebase package in app manifest, lockfile or installed modules | Add [modular JS SDK](https://firebase.google.com/docs/web/setup) for later Auth and read-only viewer tests. Optional for a Python-only receipt test. |
| Firestore emulator | No local CLI, emulator cache or workspace firebase.json | Requires Java and [CLI emulator download](https://github.com/firebase/firebase-tools/blob/master/src/commands/setup-emulators-firestore.ts). |
| Authentication emulator | CLI unavailable | [Provided by firebase-tools](https://github.com/firebase/firebase-tools/blob/master/src/emulator/auth/index.ts). No separate Auth JAR. |

## Exact proposed setup after separate approval

PowerShell from the repository root. These commands download software and change the machine, npm manifests, lockfile or virtual environment. Review pinned versions and retain the selected dependency resolution in the approved change. [Microsoft OpenJDK installation](https://learn.microsoft.com/en-us/java/openjdk/install).

~~~powershell
winget install --id Microsoft.OpenJDK.25 -e
~~~

Reopen PowerShell to refresh PATH. Use the existing interpreter and npm.cmd without changing execution policy.

~~~powershell
java -version
node --version
npm.cmd --version
npm.cmd install --save-dev --save-exact firebase-tools
npm.cmd install --save-exact firebase
.\detection-engine\.venv\Scripts\python.exe -m pip install firebase-admin
.\detection-engine\.venv\Scripts\python.exe -m pip check
.\detection-engine\.venv\Scripts\python.exe -B -c "from firebase_admin import firestore, auth"
.\node_modules\.bin\firebase.cmd --version
.\node_modules\.bin\firebase.cmd setup:emulators:firestore
~~~

For the later isolated check, prepare a dedicated local firebase.json with Auth bound to 127.0.0.1:9099, Firestore to 127.0.0.1:8080, UI disabled and explicit deny-all Firestore rules for browser clients. Review config and available ports first. No login, project linking, deployment, application-default login or service-account file. Use only demo-prefixed IDs with fresh emulator state. Example future command from the root with an approved config at the specified path

~~~powershell
.\node_modules\.bin\firebase.cmd emulators:start --only firestore,auth --project demo-fireguard-local --config .\firebase.json
~~~

In an isolated test process, set the following values before SDK initialization. Discard the environment on exit.

~~~powershell
$env:GCLOUD_PROJECT='demo-fireguard-local'
$env:FIRESTORE_EMULATOR_HOST='127.0.0.1:8080'
$env:FIREBASE_AUTH_EMULATOR_HOST='127.0.0.1:9099'
~~~

Set the same explicit projectId in both clients. Require exact demo ID, matching loopback endpoints, no production credentials and both healthy local emulators before proceeding. Fail closed on mismatch or unreachable emulator. Admin endpoints omit schemes. Browser tests must explicitly use connectFirestoreEmulator and connectAuthEmulator before use. See [Firestore emulator](https://firebase.google.com/docs/emulator-suite/connect_firestore) and [Auth emulator](https://firebase.google.com/docs/emulator-suite/connect_auth). The [server SDK bypasses Firestore rules](https://firebase.google.com/docs/firestore/security/get-started). Test viewer rules separately. Emulator results cannot certify IAM, cloud persistence, latency or billing.

## Smallest integration plan for review

Preserve [Batch D's data paths and lifecycle rules](firebase-integration-proposal.md) with the [frozen registration](room-session-registration.md). No adapter implemented in G.

1. **Ownership.** [Store.deliver and _drain](../src/detection_engine/delivery.py) synchronously call Adapter.send(dict) and validate Ack. The oldest non-dead row blocks followers until due. [Gateway](../src/detection_engine/gateway.py) currently drains only the mock after nonphysical capture. Never invoke synchronous network I/O in acquisition. A later approved refactor should separate selection and completion on the one SQLite owner thread, keeping existing checkpoint transactions and the synchronous test path.
2. **Bounded dispatch.** After commit, poll completion and select at most one due row per iteration. Verify checksum, schema, stable key, trusted source, session and registration. Use one worker thread, one request Queue(maxsize=1), one result Queue(maxsize=1), nonblocking owner operations and at most one outstanding request total. Pass immutable canonical UTF-8 bytes, key, checksum, frozen context and attempt token. Only the owner touches SQLite. A busy worker leaves further rows on disk. No mirrored RAM backlog or success on enqueue.
3. **Create and reconcile.** The worker owns the Admin client. Use [DocumentReference.create](https://docs.cloud.google.com/python/docs/reference/firestore/latest/google.cloud.firestore_v1.document.DocumentReference) with explicit timeout and retry=None for samples, severity and health. Store original bytes once, digest, verified binding, source order and separate server receive time. For incidents retain the proposed [transaction](https://firebase.google.com/docs/firestore/manage-data/transactions) reading target and required predecessor before create, with no side effects in the callback. Missing lineage blocks dependent events. Require reviewed durable order/predecessor metadata first. Never use overwrite or upsert.
4. **Durable disposition.** Return Ack(key, True) only after committed write result or an existing document verified by a fresh read. For AlreadyExists/Conflict, compare exact bytes, key and immutable scope, excluding receive time. Equal retransmission succeeds once. A mismatch preserves the first document, records restricted conflict evidence and returns Ack(key, False, retryable=False) for local dead-row retention. Inconclusive read or failed evidence capture retains the original pending item for reconciliation. Lost replies and crashes repeat the same path and body. The in-memory mock cannot establish durable deduplication.
5. **Completion.** Match the attempt token, unchanged pending key and checksum, exact Ack type contract and boolean fields. Reuse owner-only conditional delete after positive confirmation. Stale, malformed or wrong-key replies cannot delete. Retryable failures retain the row. Existing defaults schedule 1, 2 and 4 second delays, then retain a dead row on the fourth failure. A deferred head can stall followers. Surface dead rows and unresolved incidents to the operator.
6. **Time and shutdown.** Proposed first test budget is 2 seconds per RPC within 5 seconds total per attempt, clipped to the remaining monotonic budget. Disable implicit retries, bound transaction attempts and verify SDK commit deadlines before enabling incident sends. Never count an unfinished poll as failure. Pause dispatch on known outage, missing authorization or quota exhaustion. Use bounded recovery probes with backoff and jitter. Hold on ambiguous completion. On stop, stop scheduling, signal the worker, poll results and join within the attempt budget. Apply only confirmed matching results while the owner is open. Persist pending work and flag an incomplete stop on overrun. A Python thread cannot forcibly cancel a hung RPC. Verify actual SDK shutdown behavior in fault tests before claiming a hard exit bound.

## Spark budget and storage stop

[Firestore free quota](https://firebase.google.com/docs/firestore/pricing) covers one eligible database per project with 20,000 writes, 50,000 reads and 20,000 deletes per day, 1 GiB storage and 10 GiB outbound per month. Daily reset is around midnight Pacific. Plan against remaining shared usage, including earlier demos, listeners, verification reads, markers and conflicts.

| Three rooms, 180 minutes, two-second input | Event documents | With start/end | Margin vs fresh daily write quota |
|---|---:|---:|---:|
| Telemetry alone | 16,200 | 16,202 | 3,798 |
| Batch F mixed | 16,284 | 16,286 | 3,714 |
| Batch F repeated sensor loss | 48,420 | 48,422 | -28,422 |

The last profile needs at least three daily allowances. A 75,000-row outbox does not confer a cloud budget. Before dispatch, reserve marker and conflict headroom, deduct verified project use and conservative local reservations for uncertain writes. Persist budget state for restart or pause until verified. Start with a paced ceiling of three sends/s, burst one, one in flight. Measure sustained drain against the nominal 1.5 telemetry/s plus transitions. Defer excess backlog in order, including across quota resets. Never discard, coalesce or silently thin. Unknown remaining quota or resource exhaustion pauses dispatch. A blocked head can delay critical cloud events. Local decisions remain rule-based.

[Batch F capacity](gateway-capacity-configuration.md) supersedes D's earlier configuration assumption. The 75,000-row --demo-preset remains available, the default remains 10,000. Both pending and dead rows count. The preset plans 64,800 new slots before extra health transitions. If an event group exceeds capacity, the SQLite transaction rolls back and capture can stop even on a critical sample. A recording may be incomplete. Preserve database, WAL and evidence. **Open reliability issue** — separating durable local detection from a full delivery queue requires separate approval and crash/recovery tests. This batch leaves transaction boundaries unchanged.

## Next isolated verification

With approval, test emulator-only create, ACK loss and exact read-back, C01, sender process restart with emulator still running, wrong ACK, slow requests, forced outage, quota pause, shutdown and denied browser writes. Keep emulator data loss distinct from a sender restart. Measure queue bound, acquisition latency and retention. Do not enable physical or live cloud routing.
