# D3-T17 | Bounded session queries

This document supersedes the whole-stream reader described in [Batch K](dashboard-firebase-integration.md). Open the same local Firebase viewer route. The standalone simulator remains separate. The [registry](../../src/demo-sessions.json) selects a session, and the [feed](../../src/sessionFeed.ts) subscribes within the [bound scope](session-binding.md). A legacy receipt with only a body and checksum cannot answer these queries. No old rows are relabelled.

## Read model

The event writer keeps each original key, canonical body string and checksum. It adds the acquisition ID and a numeric `at` copied from source elapsed seconds. Telemetry has `sample_room`. Every transition has `state_room`. Incident receipts also carry `incident: true`. There is one Firestore document per event, including incident transitions that serve both room and history queries. The viewer checks acquisition, room, index fields, synthetic provenance, stored body checksum, event schema and document key before use.

| Listener | Equality filter | Descending field | Limit |
|---|---|---|---:|
| Per-room telemetry | sample_room = registered room | at | 60 |
| Per-room latest transition | state_room = registered room | at | 1 |
| Incident history | incident = true | at | 60 |
| Session marker and runtime | two direct documents | — | 2 total |

For three rooms the listener set returns at most 243 event slots plus two documents. Overlapping slots can refer to the same document. The former 20,000-document session rejection is gone. The in-memory projection rejects a window larger than its 243-slot bound. Each history can retain one extra page of up to 60 rows, at most 240 historical slots if all three room pages and the incident page are open. Pages replace one another. SDK caches and in-flight callbacks can consume additional memory. No claim is made about a fixed browser RSS.

The [query cursor](https://firebase.google.com/docs/firestore/query-data/query-cursors) is the last document snapshot, which includes the document identity when times tie. **Older** reads one server page. **Latest** returns to the subscribed window. A full final page can lead to an empty following page. The chart labels its actual page interval. Newly inserted historical backfill may require returning to Latest and paging again. No snapshot isolation across manual page requests is assumed.

## State and access

The incident table shows lifecycle receipts. Per-room state comes from the latest delivered transition independently of the selected history page. Each transition carries severity, health, incident identity and action. A closure explicitly clears the incident even when severity remains unknown. State copies from the same transition agree. Missing transitions produce unknown state. Partial room coverage never presents a definitive zero. The count represents last reported incidents, which can lag the local engine during deferral. Browser sample inactivity and [runtime expiry](runtime-status-contract.md) are independent.

On session changes the old hook unsubscribes. Revision checks prevent late decode results from replacing newer windows. Session marker mismatch or permission denial removes the view. Server confirmation is required before rendering. The SDK reconnects after transient failure. Only a granted UID can read a synthetic session. The [rules](../../firestore.rules) deny event lists above 60 or without a limit, cross-session reads and client writes. Existing unbound demo rules remain separate.

[Three composite indexes](../../firestore.indexes.json) each use the equality field ascending and `at` descending in the events collection. The unqueried body is exempt from single-field indexing. The [emulator does not enforce composite indexes](https://firebase.google.com/docs/emulator-suite/connect_firestore). Confirm them in an authorized pilot before commissioning.

## Reproduction and evidence

Build and execute the commands in the [Batch L report](day3-batch-l.md). Use a clean emulator environment, installed Chrome, a free loopback preview port and the earlier [emulator prerequisites](firebase-emulator-setup.md). The fixture uses an isolated headless profile and the installed Vite preview, with no custom service. It replaces only Batch L screenshot evidence. The emulator export, temporary profile, coordination files and SQLite checkpoints are disposable.

- **Production path in a browser.** Real engine, SQLite v2, single-event worker, emulator and React viewer over the first 120 logical seconds. The browser reloads for one explicit test, then preserves the same page through actual emulator stop, export/import and reconnect. The harness compares browser time origins. It verifies denial of an ungranted session and restoration of the original session.
- **Representative large workload.** The same dedicated checkpoint continues through 10,800 logical seconds at two-second intervals. One room spikes every sixth additional sample to exercise repeated incidents. The remaining 21,361 SQLite events are copied into the disposable emulator via Admin SDK create batches of at most 300. This accelerates seeding without acknowledging or deleting any of those rows. Together with the initial 202 delivered receipts the viewer sees a 21,563-document session. This exceeds a Spark day's write allowance. No full-duration network or billing test was attempted.
- **Browser assertions.** Three room rows remain visible at the final source time, with one active CRITICAL incident. The older telemetry page covers 10,562–10,680 s. The latest covers 10,682–10,800 s. The first earlier incident is at 10,440 s. The latest incident returns to 10,800 s. Both histories remain independent of the active count. The accelerated extension has no live publisher. Disregard the superseded status as it expires.

[Expired heartbeat](dashboard-l/expired.png) · [Restored with backlog](dashboard-l/backlog.png) · [After drain](dashboard-l/recovered.png) · [Older pages](dashboard-l/large.png) · [Latest pages](dashboard-l/latest.png)
