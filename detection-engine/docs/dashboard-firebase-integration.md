# D3-T15 | React and the Firebase emulators

## Two separate views

The existing [React app](../../src/App.tsx) used fixed buildings, six sample rooms, seeded charts and alerts, a periodic waveform, browser-derived severity, simulated gateways, test controls and local acknowledgement. The default route keeps that design exercise under **Simulation mode**. Its six sample cards are unrelated to the registered room limit. It does not load the Firebase module.

Choose **Firebase viewer** or open `http://127.0.0.1:8443/?mode=emulator` when the local stack is running. The [viewer](../../src/Emulator.tsx) shares the brand, top bar, selectors, panel and table styles, metric tiles, controls and history chart. No simulated timer, locally derived severity, fake device, editable registration or acknowledgement controls run in this view. The only periodic timer updates browser age.

## Running the reproducible demonstration

From the repository root, use the [installed tools](firebase-emulator-setup.md), Chrome under Program Files and a clean shell without production credentials. Ports 8443, 8080, 9099, 4400, 4500 and 9150 must be free.

```powershell
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run build
node --experimental-strip-types --test detection-engine/tests/dashboard.test.mjs
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py --dashboard
```

The last command runs the protected emulator checks plus the [Python driver](../tools/check_dashboard.py) and [Chrome checks](../tests/dashboard_browser.mjs). It launches the built UI through Vite preview on loopback. The fixture creates a fresh v2 database, grants one disposable operator access to one stream and passes random emulator credentials by private process input. It uses a temporary Chrome profile. Browser captures overwrite only the four evidence PNGs under `docs/dashboard/`. Auth and Firestore are stopped, exported locally, then restored for the restart phase. The temporary working directory is removed after the run. No standing demo account or running service remains.

For a manually maintained isolated session use the same emulator settings, a clean disposable emulator, the selected synthetic source and a separately prepared emulator-only email/password account. The trusted fixture grants that UID by creating `environments/synthetic/streams/{stream}/operators/{uid}` with `operator` true. The browser cannot do this. Start the built UI with `npm.cmd run preview -- --strictPort` and sign in locally. Never enter production credentials. Sign out before closing, stop the preview and emulators, and preserve any pending database under its original binding.

## Binding and receipt handling

- The [public registry](../../src/receipts.ts) maps site and session labels to distinct synthetic streams and one to three exact room IDs. Campus / Lab exercise uses `mock-serial:batch-k`, Campus / Seminar uses `mock-serial:seminar` and Annex / Workshop uses `mock-serial:lab`. Only the first receives a grant in this test. Keep names unique in scope and preserve leading zeroes. The stream is the first 16 hex characters of SHA-256 over the Python canonical encoding of the source name and true flag as a pair. Use a new source and fresh v2 database for an independent session. Do not reuse a stream to partition runs by UI labels.
- This is the emulator subset of the [registration proposal](room-session-registration.md). Receipts lack verified node, gateway, registry revision, acquisition UUID and session marker. Public labels cannot prove those associations. No physical or replay selector exists. A future physical implementation requires an approved immutable binding and separate project.
- The modular SDK uses only `demo-fireguard-local`, Auth at `127.0.0.1:9099` and Firestore at `127.0.0.1:8080`. Session-scoped authentication permits reload. An authenticated [snapshot listener](https://firebase.google.com/docs/firestore/query-data/listen) watches `environments/synthetic/streams/{stream}/events`. Changing session, signing out or reconnecting remounts the view, unsubscribes and discards old results. A cached first response cannot reveal a prior operator's data. A terminal failure clears the view. A transient cache-only response marks displayed values stale while the SDK retries. Reconnect creates a new listener.
- Each document contains canonical body text and checksum. The viewer checks SHA-256, document key agreement, schema, stream, exact synthetic notice and flag, registered room and event fields. It sorts by source elapsed seconds, maps transition state independently from telemetry and uses immutable document IDs for the receipt map. The Python sender validates source-derived identities. The browser cannot authenticate the original acquisition. A conflicting state at the same source instant or an invalid receipt makes the session unavailable.
- An unindexed body and hashed document IDs preclude a reliable latest-first query. The viewer requests up to 20,001 documents and refuses to display a partial session above 20,000. This local design choice fits the nominal 16,200 samples plus 3,800 other receipts. Higher churn can exceed it. Memory and initial reads grow with session size. A full three-hour browser load has not been benchmarked.
- Raw ADC channels use 0–4095. Missing, invalid and out-of-range fields show **Unavailable**. Temperature and humidity are shown in °C and percent. The shared chart uses source elapsed seconds and retains its existing rounded display. Severity, health and incident actions come from engine transitions. An explicitly closed incident can have UNKNOWN severity.
- **Receiving** indicates a more recent source sample reached this browser. Initial data has unknown age. Ten seconds without progress marks the row stale. This is a viewer inactivity limit only. **Connected** means the last listener snapshot was server-confirmed. Browser receipt time cannot prove capture freshness, uninterrupted connectivity or a drained outbox.

## Missing contract

The immutable receipts provide no local process heartbeat, trusted receipt timestamp, worker pause reason, outstanding counts or delivery watermark. The footer marks those metrics unavailable. Use [closed-checkpoint reconciliation](dead-event-reconciliation.md) for local evidence. A future small, separately authorized status record could carry the bound acquisition, last source progress, server timestamp, local engine status, worker state, pending/deferred/dead counts and degradation reason with a documented expiry. It needs scoped rules and a write budget. No such document was added.

## Evidence

The synthetic run supplied 60 two-second samples in each of three rooms over 120 logical seconds. The deliberately small four-slot admission limit forced deferral without changing general or demo presets.

[Normal](dashboard/normal.png) → [Critical and missing sensor](dashboard/critical.png) → [Closed while severity is unknown](dashboard/closure.png) → [Recovered](dashboard/recovered.png).

Browser checks covered WATCH at 76 s, CRITICAL at 78 s, inactivity, reload, unauthorized session denial, switching back, explicit reconnect, pre-drain state after emulator restore, closure at 86 s, normal readings at 120 s and sign-out. Python tested actual emulator unavailability with the sender running. Browser instances were restarted between phases. Continuous browser reconnection across a service shutdown remains unverified.
