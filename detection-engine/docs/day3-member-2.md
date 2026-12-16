# Member 2 handover | D3-T03

**Proposed for joint review. No API or migration approval assumed.**
The v1 mock accepts different bodies under one key. Local pending rows already
have a conflict guard. Please confirm these receiver decisions before coding.

| Topic | Proposed agreement |
|---|---|
| Registration | Resolve site, Gateway, RoomNode and assignment revision to a building, floor and room at acquisition. Preserve delayed events under their original assignment. Hold unverified identities. |
| Session | Persist one random UUID per acquisition epoch. Resume only with evidence of continuity. A reboot starts a fresh epoch. A retry keeps its original epoch. |
| Event | Freeze the [ordered identity vector](day3-identity-review.md#candidate-identity-vector). Use wrap plus sequence for telemetry and a durable transition ID per fan-out with separate keys by kind. Retain incident ID and action ordinal. |
| Deduplication | Keep key and canonical immutable envelope with the effect in one durable transaction. An identical retry returns success once committed, even after restart. Agree the retention horizon before any expiry. |
| Conflict | Same key with different bytes preserves the first result. Quarantine both versions and return a terminal negative after recording the conflict. Storage failures remain retryable. |
| ACK | Exact key only after commit. Missing, malformed or wrong-key response keeps the sender row. Delivery never acknowledges an operator action or closes an incident. Hold gaps for ordered recovery. |
| Replay | Separate live, replay and lab permissions, storage and effects. Replay gets a fresh session even for physical input. Never promote by flag or notice alone. |

Please confirm the registration authority, reboot evidence, cross-language
canonicalization fixtures, maximum offline interval, conflict reviewer,
gap recovery owner and legacy v1 drain strategy. The [test vectors](../tests/fixtures/day3_identity.json)
are synthetic review inputs. No endpoint, external delivery or credential
exchange is requested.
