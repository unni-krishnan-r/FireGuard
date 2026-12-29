# FireGuard H4.21 · Deployment and demonstration

For current physical deployment, hosted operation, notification tests and owner approvals, use the [H4.22 handoff](../detection-engine/docs/H4.22_HANDOFF.md). The H4.21 deployment notes below describe the earlier simulation release.

## Academic demonstration

From the repository root run `npm.cmd run demo:buildings` and open [FireGuard](http://127.0.0.1:8742/). Use the three temporary sign-ins printed in the private terminal. Keep the terminal off the projector. No setup, boards or hosted credentials are needed.

1. Sign in as **demo-owner** and select North Hall. Open **Devices** and simulate heat on one node.
2. In a separate window sign in as **demo-officer**. Acknowledge the North Hall incident. **demo-occupant** sees only South Hall. A dry-run receipt means local acceptance only.
3. End the drill as owner and observe resolution. Ctrl+C discards this classroom session.

## Other modes

Run `npm.cmd run buildings` from the repository root with Node 24.13 or compatible newer Node 24. Open [the local control center](http://127.0.0.1:8742/). The Node SQLite warning is expected. This entry point builds in memory and serves only the simulation on loopback. The building view and demo dashboard now share the FireGuard entry point. Choose **Demo dashboard** and **My buildings** to switch. The demo uses independent sample data. The Firebase drill and operational viewer retain their existing entry points.

For Firebase Auth and Firestore synchronization use `npm.cmd run buildings:cloud` instead. Open the same URL. Use only disposable accounts. This mode uses the project's cached JDK, Firebase CLI, Python environment and loopback checks. It starts fresh with each launch. The emulators use 9099, 8080, 9150, 4400 and 4500. Stop the launcher before switching modes or starting other emulators. Run `npm.cmd run test:buildings:cloud` for the emulator integration and Chrome tests.

1. Register a disposable username and password. Create a building. In **Locations**, add a floor and a numbered room. Use **+ Building** for a second site.
2. Under **Devices**, generate and pair a gateway, then a node. Select the gateway and room before confirming. Each synthetic fixture has one five-minute code tied to its building, type and serial. The simulator supplies the code itself. This exercises assignment and atomic redemption, without proving physical possession.
3. Register other test accounts in independent windows. In the owner's **People** tab assign an occupant or emergency officer by username. Membership applies to one building. Both can view readings and incident history. Owners and officers can acknowledge. Only owners manage devices, drills and membership.
4. Select **Simulate heat** on an online node. Try powering off its gateway. Acknowledgement and loss of fresh data both leave the incident open. **End drill** and restore power to produce a normal sample. The inbox retains resolved notices until individually dismissed.
5. Stop with Ctrl+C. Accounts, assignments, simulated power and heat settings, incidents and inbox entries persist in `~/.fireguard-simulation/buildings.sqlite`. Sessions expire after eight hours or a server restart. Use `npm.cmd run buildings -- --temporary` for an in-memory session.

The server simulates devices every two seconds even without an open browser. It checks disposable per-device credentials, derives the room from the registry and hides readings after six seconds without a fresh sample. The simulator and receiver share one local trust boundary. Keep it local and use test data only. No FG3 device keys, production Firebase accounts or production sensor thresholds are used. New incidents are recorded with per-member inbox entries in one transaction. No external notifications are sent.

Run `npm.cmd run test:buildings` for the isolated service tests and `npm.cmd run test:buildings:browser` for the disposable Chrome flow on Windows.

## Deployment readiness

**27 December 2026 verification.** The full offline Python run passed 736 tests in 197.16 seconds with the installed NDK compiler selected via `FG3_CXX`. TypeScript and 34 JavaScript tests passed. Four separate RTDB checks passed. The Firestore tests covered scoped reads, denied mutations, worker restart, stale writes and restoration of both disposable local stores. Chrome passed the multi-building simulation and the read-only records workflow, including clearing the prior site on denied access. Both ESP32 trial sketches compiled offline. No physical or hosted validation is implied.

Run `npm.cmd run test:deployment` with emulators stopped. This checks client types, the application, release inventory, derived views, candidate operational rules, trial restart protocol, wireless reconnect and both browser workflows. `npm.cmd run test:offline` runs the full offline Python suite. The root synthetic rules are strictly for emulators.

**Offline preparation.** Copy [the public inventory example](inventory.example.json) outside Git. Replace its bindings with the approved public bindings from commissioning. Keep publication false and push in dry-run mode. Use `npm.cmd run validate:buildings -- "PATH-TO-INVENTORY.json"`. The validator does not open any credential, checkpoint or device. Use unique physical aliases and globally distinct room IDs. A site can have several gateway bindings. Each current wireless binding serves one room.

**Receiver handoff.** ESP-M uses Wi-Fi and Firebase RTDB without a laptop cable. A separate always-on receiver owns the proof gate. On reconnect the receiver discards traffic from earlier connections. Installed firmware can resume an already authorized boot. A new ESP1 reservation stays on hold. The [new restart protocol](../firmware/tests/BOOT_TRIAL.md) is an offline experiment only.

**Production integration still disabled.** After approval, provision the matching public binding at `environments/operational/buildings/{site}/routes/{room}` and a role document at `members/{uid}` under the same building. Require verified password sign-in and the explicit `fireguard_buildings` claim. Review [the candidate rules](../firestore.operational.rules) alongside the separate RTDB rules. Only a trusted provisioner manages roles and routes.

Use one [ProjectionWorker](../detection-engine/src/detection_engine/building_worker.py) per acquisition with a separate persistent queue path, the commissioned event writer and validated inventory bytes. Connect the approved receipt-create source to `submit(full_document_name)` and acknowledge that event only after submit returns. Run `poll()` on the same worker thread until idle. Supervise holds and close the queue and writer on shutdown. The [bridge](../detection-engine/src/detection_engine/building_bridge.py) rereads the immutable receipt and pinned route in a transaction. Budget for an additional write per updated room or incident. Keep receiver acknowledgement independent. The hosted trigger, supervisor and production permissions have not been activated.

After an approved viewer build, open `?mode=operational&buildings=1`, sign in and enter the registered site ID. The [read-only screen](../src/BuildingRecords.tsx) clears cached and denied views and labels expired samples. It presents historical values. Use the session viewer for verified coverage. The local classroom launcher cannot access this production path.

**Push.** The simulator persists data-only payloads in its local test sink. Lost confirmations are deduplicated. Permanent failures or six failed attempts stop retries. Revocation removes the recipient's queued work. Real delivery still needs an authorized provider, opted-in device registration and a service worker. Never use the test sink as delivery evidence.

## Simulator boundaries

- Firebase mode authenticates disposable usernames as emulator email accounts. A single registry worker owns the in-memory SQLite command store. It commits changed per-user directories and building views to Firestore in one batch, including deletes on revocation. The app reads through the signed-in user's ID token. The synthetic rules allow only individual reads under the matching UID. Clients cannot write or list projections. Sign in again on token expiry.
- This is one-way synchronization with authenticated reads. Each building view is one JSON document per member. Production needs durable authoritative storage, pagination and per-room updates before scaling. A failed publish can leave a prior projection visible until retry. Check current state before resubmitting an interrupted command. Never deploy these synthetic rules.
- The in-process `store.ingest(auth,packet)` accepts paired synthetic gateway and node IDs and their disposable secrets. The gateway must have a recent heartbeat. Supply `at` in Unix milliseconds plus nullable `temp`, `humidity`, `mq2` and `flame`. The worker validates routing, limits and freshness and persists the timestamp watermark. No client API can submit sensor data. This simulator contract does not authenticate physical boots.
- Incident transactions create per-member delivery jobs. A background worker rechecks membership, skips superseded opens, uses stable deduplication keys and retries failures with capped backoff. **Dry run complete** records simulated processing only. Delivery to an actual endpoint is disabled.

## Physical deployment checklist

**Mounted service takes priority.** Follow the [isolation and single-cable procedure](../detection-engine/docs/MOUNTED_SERVICE.md). Keep ESP1 seated and treat the current physical reservation as unknown.

1. Obtain owner approval for the target site, hardware inventory, roles and project. Reconcile the freshly inspected floor with the independent reservation log before any physical session. Keep the backlog and both protected profiles isolated.
2. Provision a durable receiver with a single writer per acquisition. Bind approved hardware identities to gateway, node, site and room. Keep FG3 keys in the receiver's protected store. Review a destination-pinned handoff and rollback procedure before authorizing any checkpoint changes.
3. Connect the queue and viewer as above. Preserve raw optical values, channel quality and detector transitions. Never feed physical observations into simulator thresholds or substitute a timestamp for the FG3 cursor.
4. Stage separate least-privilege relay, receiver and viewer grants. Validate cross-site denials, membership revocation, quotas and outage behavior in staging. Obtain separate authorization for production configuration, provisioning, any firmware deployment and any hosted write.
5. Verify the one-second proof budget, power-cycle holds, offline behavior and calibrated detector inputs on authorized hardware. Keep automatic boot advancement disabled until the independent attestation design below is implemented and validated.
6. Obtain approved recipients, opt-in, push credentials and an escalation policy. Test a non-emergency staging channel before separate approval to enable delivery. No live emergency dispatch has been configured.

## Physical checkpoint · 27 December 2026

The interrupted generation 93 attempt left **no visible new host commit**. File metadata showed only restart record 00000001 from 26 December, the local database last changed on 26 December and the commissioned database on 23 December. Neither database had a WAL or rollback journal. [Recovery code](../detection-engine/tools/generation_recovery.py) requires an exclusive new numbered append before receiver startup. [The prior validated handoff](../detection-engine/docs/H4.17_DEMO.md) recorded local 74/106 with 106 pending, commissioned 6/726 with zero pending and one inspection. Those are historical values. The full preflight was blocked by automatic review over a possible lock change. No protected contents were revalidated. The ESP1 reservation remains unknown. Keep the physical hold, peer fences and backlog intact. Never infer permission to reuse 93.

## Path to unattended operation

**Transport.** Reuse ESP-NOW and the [ESP-M Wi-Fi relay](../firmware/MainUnit/FirebaseRelay.h). ESP-M needs power and Wi-Fi. Run the [Python receiver](../detection-engine/src/detection_engine/firebase_relay.py) on an always-on site appliance or low-latency regional worker with durable storage and one fenced writer per acquisition. Use the existing authenticated TLS RTDB up/down slots. Skip stale reconnect snapshots and keep the one-second FG3 proof deadline. Measure complete round trips before enabling a site. Report lost coverage on timeout. Publish verified receipts through the existing outbox only after an approved, destination-pinned handoff.

**Scale.** The current wireless firmware and [binding](../detection-engine/src/detection_engine/binding.py) enforce one room per relay. Start with separate acquisitions. For multi-room gateways add per-peer slots and fair scheduling, version the bindings and test explicit gateway/room/direction allowlists in the emulator. Keep parent paths closed because [Firebase grants cascade](https://firebase.google.com/docs/database/security/core-syntax). Preserve the existing three-key gate limit by partitioning receivers. Map immutable acquisition and room identities to buildings on the server. Require enrolled hardware to prove possession independently of the owner's pairing code. Use Firebase Auth UIDs for hosted memberships and recheck membership for every read, mutation and notification.

**Power cycles.** [Room1](../firmware/Room1/Room1.ino) reserves a generation during radio startup. Channel rediscovery normally stays in the same generation. The [monitor](../detection-engine/tools/room_monitor.py) pins a single expected generation and rejects a changed boot before issuing its challenge. A valid sample MAC and live proof alone cannot attest a durable reservation. The deployed protocol lacks that evidence.

For a future, separately commissioned protocol, retain same-boot ordering and fresh proofs on reconnect. For a new boot require an independently protected monotonic device counter and attested reservation bound to device, acquisition, boot ID and fresh server nonce. Maintain an independent durable server high-water mark shared across receiver profiles. Authorize only the next consecutive reservation under a single writer lease. Journal a pending authorization before issuing a one-use ticket. Require matching readback attestation and timely FG3 proof before atomically advancing the cursor and recording the receipt. Retry an interrupted authorization idempotently only for the same proven reservation with fresh challenges. Hold on gaps, reused boots, rollback, missing attestation, peer conflicts or uncertain commits. Confirm hardware support and a provisioned trust anchor first. Existing ESP1 remains supervised.

**Background delivery.** A hosted worker should consume a transactional outbox keyed by incident, transition and recipient. Recheck grants and opt-in immediately before delivery, invalidate revoked tokens, retry with deduplication and distinguish delivery from acknowledgement. Use a [Firebase Messaging service worker](https://firebase.google.com/docs/cloud-messaging/web/receive-messages) for approved web push with minimal content and an authenticated link. Keep transport disabled until recipient approval and isolated end-to-end validation.
