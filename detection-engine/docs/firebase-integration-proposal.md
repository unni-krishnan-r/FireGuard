# Firebase integration proposal | One to three registered rooms

16 December 2026 · Architecture only. No Firebase client, deployment or
database change has been made. API, permissions and session binding need approval.

## Proposed path

~~~text
RoomNodes → Gateway → serial decoder → local rules and advisory ML
                                            │
                              SQLite checkpoint + durable outbox
                                            │
                         bounded SDK worker on the same trusted PC
                                            │
                              Firestore Standard on Firebase Spark
                                            │
                      authenticated React listeners → Recharts dashboard
~~~

The [Admin Python SDK](https://firebase.google.com/docs/admin/setup) provides
direct Firestore access through the [official Python client](https://firebase.google.com/docs/firestore/quickstart).
No custom API server, deployed Function, message broker or persistent VM is
needed. Require a trusted laptop. Do not distribute privileged credentials
to students' browsers or firmware. Use Firebase Auth and the modular Web SDK
for operators. Serve static files locally or on classic Hosting. Keep FCM
disabled and use on-screen prototype messages only.

## Current boundaries

- [gateway.py](../src/detection_engine/gateway.py) processes serial input
  synchronously. Mock delivery occurs after nonphysical capture. No continuous
  cloud sender exists. [runtime.py](../src/detection_engine/runtime.py)
  defaults to telemetry_every=0. Full upload would select 1 explicitly.
- [delivery.py](../src/detection_engine/delivery.py) owns one SQLite writer,
  atomically persists a checkpoint and pending envelopes, checks ACK type
  and key, and keeps dead rows. Delivery is blocking and caller-driven.
  Do not put an unbounded network call inside the sampling loop.
- The [React app](../../src/App.tsx) currently simulates login and readings.
  Future connected mode must disable that timer and simulated alerts. Show
  provenance, acquisition age, backlog and connectivity separately. If the
  internet fails, the current local engine console remains available. There
  is no live browser-to-local-engine bridge today.

## Data model proposal

Separate projects for synthetic development and any approved physical demo.
Use a dedicated emulator project for replay. The site below is authorized
as a whole for one presentation operator. Avoid personally identifying labels.

| Firestore path | Contents and owner |
|---|---|
| sites/{site} | Small versioned registry with one to three enabled assignments, building, floor, canonical room, UI room ID, Gateway alias and RoomNode alias. Approved administrator only. |
| sites/{site}/sessions/{sid}/markers/{start or end} | Immutable start mapping snapshot and end status including capture time basis, session origin, software/config revision and completion state. |
| sites/{site}/sessions/{sid}/rooms/{room}/samples/{key} | One immutable document per selected telemetry event. Store canonical sender bytes, trusted context, stable source order and server receive time. The document itself is the receipt. |
| sites/{site}/sessions/{sid}/rooms/{room}/events/{key} | Immutable incident, severity or health envelope. Preserve transition ID, original incident ID, causal order and null sequence where applicable. |
| restrictedConflicts/{conflictRef} | Private, access-controlled record of original reference, incoming digest, evidence reference and disposition. No operator web access. |

Keep immutable sender bytes once, in a non-indexed field. Expose only reviewed
envelopes suitable for a site operator. Parse to chart values in the UI.
Index only the necessary order and filter fields. No per-reading latest-state
mirror. Use [bounded snapshot listeners](https://firebase.google.com/docs/firestore/query-data/listen)
on the newest 30 samples and 30 events per room, plus two markers. Maintain
chart history in memory. Request missing older events in bounded pages before
claiming complete lifecycle history. A late viewer needs the selected site
and session ID from the operator, not a scan across sessions. Disable UI
changes that purport to resolve a real incident.

### Registration and identity

1. The owner chooses a site and registered rooms for each demonstration.
   Reject more than three active assignments, duplicate IDs, unknown or
   ambiguous room mappings and mismatched revisions. Keep a validated local
   registry snapshot for offline use. Reconcile it on reconnect before upload.
   Current serial room text does not prove device identity. Do not map a raw
   flame ADC directly to the UI's flame boolean. Polarity remains unverified.
2. Bind a random acquisition UUID, environment, site, assignment revision,
   source continuity and trusted room set to a dedicated outbox before
   uploading. Pin the binding through restart. Recording UUID alone cannot
   establish that an older pending row belongs to this session. Require
   durable, unambiguous binding before any cloud write. Keep legacy ambiguous
   rows local for reconciliation. Never change the existing v1 key or body.
3. The remote namespace contains the verified session. Derive collection
   and room only from validated immutable input. Separate verified new runs
   from restarted processes. A proven continuation reuses its original
   namespace. A reboot or counter reset without continuity evidence needs
   review. The current DATA line lacks authenticated boot identity. Never
   reassign old rows to the active presentation or use wall time for ordering.
4. Session refresh must preserve active incident lineage. Require a durable
   predecessor reference across any approved handoff. If continuity is
   uncertain, suspend cloud projection and show an unresolved state. The
   proposed ordering metadata and predecessor binding need new tests and
   approval. They are outside the current v1 envelope.

## Managed acceptance protocol

1. Before sending, validate environment, registration, immutable scope, v1
   metadata consistency, schema, values and freshness labels. Canonicalize
   using existing sender bytes. Keep derived receipt timestamps outside
   equality. Reject ambiguous formats. A digest may speed comparison but
   never authorizes success without matching immutable content.
2. For telemetry, severity and health, use [DocumentReference.create](https://docs.cloud.google.com/python/docs/reference/firestore/latest/google.cloud.firestore_v1.document.DocumentReference)
   at the deterministic path. Await the committed result. It is one create
   per new event. Never overwrite on conflict. If already present, read the
   committed receipt and compare canonical bytes and stable binding.
3. For incident actions use a [Firestore transaction](https://firebase.google.com/docs/firestore/manage-data/transactions).
   Read the target first, then the declared predecessor when applicable.
   Create only if new and causally valid. Use a single authorized ordered
   producer per assignment. Check opening, escalation, closure, incident ID
   and predecessor against the durable local lineage. No external effects
   inside a retried transaction. A missing predecessor stays unresolved.
   Block dependent incident advancement until journal reconciliation. This
   proposal does not solve competing writers or guarantee global ordering.
4. Return a typed positive ACK with the exact local key after committed
   creation or an exact existing receipt. For a different body, keep the
   original, record the conflict durably and return a terminal negative
   with the matching key. If quarantine fails, do not claim success. Retain
   evidence locally. A conflict reference can include a content digest for
   audit deduplication only. Never create a replacement event key.
5. Unknown commit outcome, timeout, lost reply or receiver process restart
   requires the same original path and bytes. A new process consults the
   cloud receipt. An incorrect key cannot delete a row. Separate transport
   acceptance, operator awareness and rule-controlled incident resolution.
   No push delivery or browser status constitutes a durable ACK.

The immutable document remains the only managed business effect for this
prototype. If later effects are added, approve transactional effect tracking
and explicit idempotency first. Retain receipts beyond all permitted retries
and manual replay. Archive after review. Never rely on automatic expiry.

## Offline capacity and recovery

The [Python server library has no offline persistence](https://firebase.google.com/docs/firestore/manage-data/enable-offline).
Keep SQLite authoritative. Only its owner thread may read or change the
outbox. A proposed local SDK worker accepts an immutable bounded request and
returns its result to that owner. The owner alone applies the existing ACK
rules against the same pending identity. The synchronous Store.deliver
interface needs a reviewed dispatch/completion extension for nonblocking
live use. Do not open a second SQLite owner, acknowledge enqueueing to RAM,
consume retries by polling an unfinished request or send while a checkpoint
commit is unresolved. Test measured drain capacity above 1.5 readings/s
plus transitions. Use post-session sync if live delivery cannot keep up.

- A 10,000-row default outbox covers at most about 111 minutes at three
  rooms or 167 minutes at two rooms without drains, before other events.
  Dead rows count. Crossing the limit can halt runtime processing. An empty
  three-hour run needs 16,200 telemetry slots at three rooms. A modeled upper
  sample fan-out of four envelopes per observation gives 64,800 rows plus
  silent health changes, existing backlog and margin.
- Proposed preflight target for a dedicated clean run is 75,000 rows, inside
  Config's allowed range. This is a planning value, not a guarantee.
  Gateway configuration currently does not expose this parameter. Verify
  free disk including WAL, recording and indexes and benchmark the larger
  queue before approval. Monitor occupancy and oldest age. If capacity is
  unverified, select a shorter run or a locally recorded demonstration
  without full queueing before start. Never drop committed records.
- On connectivity loss, permission error or quota exhaustion pause dispatch.
  Keep local analysis and recording active within capacity. Probe with
  bounded backoff and resume only after recovery. Current default retries
  at 1, 2 and 4 seconds can otherwise turn an outage into dead rows.
  Reconcile exhausted entries manually. A deferred head can block followers
  and a dead row can leave a lifecycle gap. Do not conceal either condition.
- On recovery verify session, quota, order and immutable identity. Rate-limit
  backlog release, distinguish historical arrivals from fresh readings and
  suppress external effects. Store server receive time separately from
  source elapsed time and local receipt time. Never infer sensor UTC.

## Presentation runbook and validation gates

**Start.** Use the prepared laptop and prebuilt static dashboard. Select one
to three rooms and an explicit mode. Verify session binding, offline disk
budget, power-independent recovery evidence, quota remaining and operator
access. Open one viewer. Use local console if cloud preflight fails.
No always-running compute instance or cloud startup script is required.

**Stop.** Stop acquisition under the approved procedure, finish local commits
and seal the recording. Allow a bounded drain, report pending/dead totals,
mark incomplete sync clearly and retain the original recovery context.
Do not publish a complete end marker while unresolved work remains. Close
the writer, detach listeners and sign out. Restore on the same trusted host
or migrate only a verified, consistent snapshot with exclusive ownership.

**Later validation.** Use [demo-prefixed emulator projects](https://firebase.google.com/docs/emulator-suite/connect_firestore)
for Auth, Firestore and optional Hosting. Test three-room registration,
offline backlog, restart, ACK loss, C01, stale assignment, unauthorized UI,
replay denial, late lifecycle actions and read-only viewer behavior.
[Emulator coverage](https://firebase.google.com/docs/emulator-suite) does
not include FCM. Stub notifications. Verify real IAM, quota accounting,
network latency and deployment separately only after approval. Do not
interpret emulation as a live service guarantee.
