# Corrective architecture

## Choice of incident boundary

FG3 separates authenticated transport, sensing quality, rule authority, learned references and historical incident identity. The gateway does not infer restart from a small sequence alone. The [timing study](INCIDENT_INTEGRITY.md) determines which events can safely advance receiver state.

| Alternative | Cost and compatibility | Failure mode and decision |
|---|---|---|
| Timeout or cooldown alone | One timer, no wire change | Waiting can expire in silence. Reject as recovery evidence. |
| More generation bits, persistent per-sample counters or boot hello | Extra persistent writes or exchange, coordinated firmware deployment | Helps ordering when observed. A lost hello or a reset after signing is still invisible. Retain existing authenticated boot generation and per-boot sequence. |
| Explicit new barrier handshake | Extra message, node state and version negotiation | The final reply can race another restart. Existing proof already supplies a bounded request time. |
| Provisional state only in RAM | Small, compatible | A crash can forget pending recovery or the prior ID. Reject. |
| **Durable candidate and bounded identity guard** | Small per-room state, keyed SQLite writes, no FG3 frame expansion. At nominal cadence add one sample to close and another to retire. | Handles the original race, including restart of the owner. May merge nearby incidents or defer closure. Selected for local engineering. |
| Permanent link or mandatory operator release | Long-lived audit and staffing requirements | Can merge unrelated fires or trap the state indefinitely. Reserve for separately specified life-safety procedures. Independent review of unresolved evidence remains mandatory. |

No new device-side keys, thresholds, RF payload fields or inference model. The learned reference is a replayable bounded set of admitted measurements. Persisting medians alone would lose future eviction order. Always starting cold loses relative warnings. Indiscriminate carry-over can train on hazards or move history across devices. [Continuity controls](REFERENCE_CONTINUITY.md) use context binding, age, quarantine and supervised relearning. The 900 s trust limit is a software design choice awaiting field review.

## Sensing and actuation

An invalid sibling no longer vetoes independently usable hazard evidence in verified traffic. Eligibility for learning and recovery remains stricter. Unknown direction has no inferred sign. Opposite evidence is a diagnostic. The firmware now validates the DHT channels separately and remembers completed warm-up across timer rollover. There is no verified physical polarity, calibrated fire threshold or approved automatic all-clear in this package. ML remains advisory. See [sensor tests](SENSOR_RESILIENCE.md).

## Delivery and visibility

Durable event envelopes retain stable keys, ordering and exact acknowledgements. Only the replaceable status projection can coalesce. Explicit protected sampling limits quiet telemetry. It leaves transitions and available safety evidence intact. A single paced worker receives small batches from the SQLite owner. More concurrent writers would complicate replay and ordering. Unbounded in-memory buffering, dropping transition records and raising the ledger are rejected.

The [earlier v2 integration](QUOTA_AND_DELIVERY.md) and local-only FG3 serve different contracts. FG3 has no authorized bridge to Firestore or to remote clearance. The existing dashboard recognizes caution in supported reports and rejects ambiguous status updates. A separate end-to-end export design would need versioned semantics for continuation, unresolved evidence, identity retirement, clock, deduplication, storage limits and load admission.
