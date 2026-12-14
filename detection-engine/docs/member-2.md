# Member 2 handover · Phase 15A only

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

No endpoint, database mapping, credential exchange or remote service is assumed.
See the [proposed envelope](proposal-v1.schema.json) and [four actual mock
messages](proposal-examples.json). These are internal review materials. Never
route a synthetic example to an emergency contact or production queue.

## Proposed local contract

`delivery.Adapter.send(envelope) -> Ack(key, accepted, retryable)` is a synchronous
Python protocol. The only implementation is an in-memory mock. Messages use
`fireguard.proposal.v1`. A stream is a truncated hash of a configured source
name and synthetic flag, not a verified identity. Room is an untrusted label.
Use opaque, non-sensitive source names. The SHA-256 idempotency key combines
schema, source identity, room, message kind and transition ID or sample
time/sequence. This is a deduplication hint, not authentication.

- telemetry carries sequence and four measurements with quality. An unavailable
  or invalid value is null. Units are °C, relative humidity percent and two
  raw ADC counts. The demo samples every 50 sequence values. Runtime default
  telemetry export is off. Configure telemetry_every=1 to queue every admitted
  reading subject to available storage.
- incident describes an open, escalation or close and a durable incident_id.
- severity accompanies a change of experimental rule severity.
- health accompanies a health change, including stale or offline with no seq.
  A single transition can produce multiple kinds with different keys.
- advisory.score is an uncalibrated forest score or null. ml_review and
  hybrid_review are separate screening flags, never authority to clear an
  incident. They are carried on emitted messages, not a separate push channel.
- at_s is elapsed scenario time or estimated arrival time, never UTC.
  Model is the trusted artifact digest or null. A static warning marks this
  lab implementation. The synthetic flag records declared input provenance.

## Local delivery semantics

A single writer commits the room checkpoint and generated envelopes together.
Store.deliver drains oldest live messages by insertion order in bounded batches
(default 64). A positive ACK with the exact key permits deletion. I/O failure,
wrong key and negative retryable ACK retain the row. Subsequent calls after
1, 2 and 4 seconds allow three retries by default. Terminal rejection or
exhaustion retains a dead row for manual reconciliation. There is no automatic
dead-row purge. Earlier blocked live messages delay later ones. ACK loss can
cause repeats. Receiver deduplication and transactional acceptance are essential.
The mock keeps unique keys only within its own lifetime. It cannot prove
production exactly-once effects. Standalone runtime never sends to a service.

## Questions before implementation

1. Which registered hardware identifier and assignment revision establish room
   ownership? What happens to delayed events after reassignment?
2. Who supplies UTC reception time, boot/session identity, monotonic ordering
   and clock uncertainty? How should unknown values be represented?
3. Which versions, message kinds, evidence fields, maximum sizes and sampling
   cadence are accepted? Should advisory changes be independently delivered?
4. What authentication, transport, rotation and permission system will be used?
   How will simulation and production data be separated?
5. What constitutes durable acceptance? How long are idempotency keys retained?
   Which rejections are terminal, and how should late closes be reconciled?
6. What are the offline retention, disk budget, privacy, audit, backfill and
   manual retry policies? Who monitors halted ingestion and dead rows?
7. Which component owns notifications, operator acknowledgement and resolution?
   What reviewed policy governs critical degraded or offline incidents?

Phase 15 remains blocked pending joint decisions, a real adapter, authorization
and integration tests. No production delivery has been attempted.
