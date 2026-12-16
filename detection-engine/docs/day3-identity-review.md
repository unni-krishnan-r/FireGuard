# D3-T03 | Event identity and delivery review

16 December 2026 · Controller review draft · No Member 2 approval inferred.
Only the current behavior section describes the shipping candidate. The rest
is a design proposal. No change to the published v1 schema, sender or database.

## Current behavior and C01

In [delivery.py](../src/detection_engine/delivery.py), encode uses sorted keys,
compact JSON and rejects nonfinite numbers. The sender hashes the JSON array
`[version,[source_name,synthetic,room],kind,coordinate]` with SHA-256.
Telemetry uses [elapsed time, uint32 sequence]. Other kinds use a transition
ID. [monitor.py](../src/detection_engine/monitor.py) truncates hashes of Python
representations for incident and transition IDs. [recording.py](../src/detection_engine/recording.py)
generates a recording UUID, but that UUID is absent from this key. The stream
digest and untrusted room label do not identify registered devices.

Batch A's test_observed_same_coordinate_changed_content shows a 4095 and
a 320 gas reading at the same coordinates in separate runs. They have the
same key because their identity inputs match. This is independent of hash
strength. MockBackend.send uses setdefault and returns success even if the
saved body differs. The sender can then delete the only copy of the second
event. Restarting that mock also loses all receipts.

The local SQLite writer already compares body **and** checksum for a repeated
pending key. It aborts on different bytes within its checkpoint transaction.
Its protection ends at the boundary of one outbox and disappears after ACK
deletion. A sender-side check alone cannot establish receiver acceptance.

## Proposed identity and persistence

1. Resolve the authenticated site, Gateway, RoomNode and assignment revision
   through an effective-dated registry. Bind the exact building/floor/room
   label to those values. Quarantine unmatched, ambiguous and stale claims.
   Preserve the original assignment on delayed events. One authoritative
   Gateway owns a node per assignment. Multi-Gateway forwarding needs a
   separate deduplication decision before enabling it.
2. Allocate a random UUIDv4 per acquisition epoch for the registered pair.
   Persist its 32 lowercase hex digits, device boot evidence, lane, mapping,
   wrap counter and sequence head before first emission. Resume the same
   session only with proven continuity, including after an application restart.
   A confirmed device reboot, new capture or change of assignment starts a
   new epoch. A transport reconnect alone does not. If boot evidence is
   absent, hold ambiguous new input for review while keeping old retries
   intact. Current DATA cannot prove node boot, Gateway identity or ownership.
3. Use one stable coordinate per event. For telemetry use [wrap, seq].
   Advance wrap on confirmed forward uint32 rollover in the same epoch.
   Use the stored prior epoch for an unambiguous late pre-wrap sample.
   Reject or hold half-range ambiguities, stale unknown frames and suspected
   resets. The current tracker’s possible_restart is a hint only. Repeated
   frames reuse the originally frozen envelope. If raw values differ under
   the same coordinate, record a conflict before any duplicate filter.
4. For a new rule transition, allocate and persist one opaque transition
   UUID. Use it for every kind in the fan-out, including silent health ticks
   with no sequence. Each kind still has its own key. Allocate an incident
   UUID only at open, then retain it through escalation and closure across
   restarts and session changes for the same verified assignment. Persist
   a contiguous ordinal for incident actions only. Preserve legacy active
   IDs. Never close on connectivity loss, operator ACK or model score.
   Reassignment with an active incident requires explicit reconciliation.
5. Commit the input cursor, assignment/session state, wrap history, active
   incident, ordinal, transition IDs and immutable outbox bytes together.
   Crash before commit means no send. Crash after commit means retry from
   stored bytes. Do not recreate a transition from wall time or re-run ML
   for a pending message. Retain the input journal through commit.

### Candidate identity vector

The review fixture uses this exact ordered ASCII JSON array as UTF-8 input
to SHA-256, with lowercase hex output. No whitespace or final newline.

~~~json
["fg-review-1","lab","site-a","gw-a","node-a","B1-F1-R101",3,"00000000000040008000000000000001","telemetry",[0,7]]
~~~

Expected digest `2221bf61842e4b68e80deadfbf9cb503efcbdd10a68b7dd3578a6a7e4217e3f6`.
The fields are profile, lane, site, Gateway, node, room, assignment revision,
session, kind and coordinate. Keep identity fields restricted to validated
ASCII tokens and unsigned integers. The review profile is private to tests.
Measurement values, arrival times and content digests never select a new key.

### Canonical comparison

Validate size, version, types, ranges, provenance and cross-field consistency
before admission. Reject duplicate JSON names, invalid Unicode and nonfinite
numbers at decoding. Compare the **entire frozen envelope**, including
identity, time, quality, config, model, evidence and advisory. Transport
headers, attempts and receiver timestamps stay outside it. Keep array order.
The Python prototype uses json.dumps with sort_keys=True, ensure_ascii=True,
allow_nan=False and compact separators, encoded as UTF-8. It distinguishes
1 from 1.0 and signed floating zero. No trimming, rounding or unit conversion
is permitted on retry. Preserve original canonical bytes. Equality requires
byte equality even when an optional digest matches. Before cross-language
rollout agree numeric types, exponent and Unicode handling using shared
golden vectors. The tests consume already-parsed trusted objects and cannot
detect duplicate JSON names. This is not a general-purpose JSON validator.

## Proposed ACK and ordering decisions

Scope receipts by trusted lane and tenant. Validate those against the
envelope. Keep live, replay and lab stores, permissions and effects isolated.
Every replay run has a fresh run/session identity and an audit link to its
source. Never authorize live routing from synthetic=false. A physical replay
can retain that flag. The test double accepts only lab and replay vectors.

| Condition | Proposed outcome |
|---|---|
| New valid event | Serialize competing inserts by unique key. Atomically record key, canonical bytes and business effect or transactional effect outbox. ACK the exact key only after durable commit. |
| Identical retry, including after receiver restart | Look up durable receipt before lifecycle checks. Return the same success with no repeated effect. |
| Same key, different bytes | Preserve the first receipt. Durably quarantine the conflicting pair once. Return accepted=false, retryable=false only after quarantine commits. Do not mint a replacement key. |
| Lost response, uncertain commit or unavailable storage | No success. Retry unchanged. Recheck durable receipts to resolve uncertain outcomes. Roll back partial effects. |
| Wrong key, malformed ACK or timeout | Sender retains the original row and applies bounded backoff. Do not let an unrelated response authorize deletion. |
| Permanent invalid event or forbidden route | Terminal negative for an identifiable key. Quarantine locally if no trustworthy key can be correlated. Never route to another lane automatically. |
| Missing incident predecessor | Retryable negative. Hold state unchanged. Recover the missing predecessor first. An exact old retry is harmless. Incompatible reuse of an ordinal, second open or action after close requires reconciliation. |
| Retry exhaustion or terminal negative | Keep dead row, raise an internal review item, preserve dependencies. Never infer incident resolution. |

The current ACK has only key, accepted and retryable. Proposed reasons belong
in a separate audit record until a wire format is agreed. Existing default
delays are 1, 2 and 4 seconds on later caller-driven attempts. The oldest
deferred live row can block its predecessor. After exhaustion that dead row
can be bypassed. Recover missing predecessors from the journal or a separate
approved recovery path. Never continually requeue the head. Review dead and
conflicting records against the sender journal, registered assignment,
receiver receipt and incident history. An authorized reviewer records cause,
decision and evidence. Redrive unchanged bytes only after resolving the cause.
Keep both variants for unresolved conflicts. A correction requires a separately
approved, linked business action. Never silently edit, purge or force a success.
Retain receipts through the full offline, retry and manual recovery horizon.
Until a maximum age is agreed, do not expire them automatically.

Delivery ACK confirms receiver acceptance. Operator ACK records human awareness.
Incident resolution follows the existing rule lifecycle. External effects need
their own idempotent consumers. SQLite tests do not prove end-to-end exactly-once
delivery, actual power-loss durability or remote service behavior.

## Proposed checkpoint migration gates

- Keep v1 reader, settings signature, user_version=1, WAL ownership and
  checksum verification intact. A schema constant change alone would break
  _pending validation, which reconstructs v1 keys. Never bulk rehash rows.
- Stop the writer. Preserve a consistent recoverable snapshot including WAL
  state. Inventory pending and dead rows in insertion order, keys, bodies,
  checksums, attempts, due times, active IDs, histories and configuration.
  Rehearse on copies and verify restore before considering migration.
- Prefer draining v1 through a negotiated legacy path. Older rows may use
  ambiguous notices. Isolate unknown provenance. Never infer a new session,
  rewrite IDs or silently discard conflicting rows. If v1 cannot be drained,
  retain a versioned v1 reader and block cutover until safe handoff is agreed.
- At a controlled boundary use an explicitly versioned store and checkpoint
  migration, with a single writer and validated active-incident continuity.
  Do not process the same input under both profiles. Stop on counts, hashes
  or state mismatches. Roll back to the verified snapshot only before new
  effects escape. After delivery, reconcile both receipt sets before recovery.

## Evidence and limits

[Vectors](../tests/fixtures/day3_identity.json) and [tests](../tests/test_day3_identity.py)
cover a fixed digest, reordered objects, distinct identities, wrap/reboot
coordinates, conflict retention, restart, ACK loss, wrong key, commit and
statement failure, ordered incidents and lane separation. They exercise the
real v1 sender against an isolated SQLite test receiver for synthetic telemetry.
Real registration, session allocation, sequence inference, parallel receivers,
physical devices, retention policy and migration remain unimplemented. Preserve
the Batch A defect observation until a separately approved mock correction.
Then replace its positive-conflict expectation explicitly and keep the original
input pair as a regression against silent acceptance.
