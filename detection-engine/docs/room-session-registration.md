# D3-T10 | Room and session registration

16 December 2026 · Registration design for controller review. The [working firmware](firmware-reliability-improvements.md) enforces local bindings. The Python and Firestore rules below describe future integration. No migration or published schema change.

## Registration record

One trusted laptop, one site, one Gateway, one to three active physical RoomNodes. Keep an owner-approved local snapshot available without Internet. No lookup service is needed. Persist the following fields in the future integration.

| Field | Constraint and meaning |
|---|---|
| site_id | Opaque site alias, unique in the selected environment. |
| gateway_id | Stable logical Main Unit alias within the site. For a new capture use this as the Gateway source argument. Preserve existing source strings exactly on continuation. |
| revision | Positive integer, increase on any assignment change. Freeze the revision and SHA-256 of canonical snapshot bytes at session creation. |
| rooms[] | 1–3 entries sorted by room_id for hashing. Count restored rooms as well. Each entry has the four fields below. |
| building_id | Literal B and ASCII digits, unique building within site. |
| floor_id | Literal F and ASCII digits scoped to building. |
| room_id | Complete wire identifier matching `B[0-9]+-F[0-9]+-R[0-9]+` in full, maximum 15 ASCII bytes. Its first two components must equal building_id and floor_id. Unique within site and usable directly as UI ID. |
| node_id | Stable logical RoomNode alias, unique in the site. A node has one room and each room one node. |

Site, Gateway and node aliases use `[A-Za-z0-9_-]{1,48}` in full. Treat bytes and case as significant, including leading zeros. No trimming, case conversion or numeric normalization. Reject duplicate or unknown assignments, count violations, mismatched references, inconsistent revisions and invalid path components before export. Preserve local observations and report a registration problem. The Gateway's expected-room list alone does not establish sender authorization.

The private provisioning record maps gateway_id and each node_id to verified station addresses. Cross-check unique, nonzero unicast addresses for the entire set, generate matching private headers and review both directions. Keep addresses, ports, personnel and credentials out of the public snapshot. USB DATA alone cannot establish which node sent it.

## Session binding

Use one acquisition per presentation for the first release. This restriction makes a session-scoped event path unambiguous. Several rooms share the same acquisition. No database is reused across independent presentations.

| Field | Lifetime |
|---|---|
| mode and project_id | Fixed physical, synthetic or replay scope with an explicit approved destination. Cloud export defaults off. |
| demo_session_id (sid) | Random UUIDv4 created once for a presentation. Operator display scope, independent of wall clock and device boots. |
| acquisition_id | Separate UUIDv4 created once for the continuous input history tied to a dedicated checkpoint. A software restart alone changes neither ID. |
| binding | Pin both IDs, mode, destination, site, gateway, registry revision/hash and snapshot, exact source identity, configuration signature and time basis. Use lowercase hyphenated UUID strings. |
| recording reference | Optional recording session ID for evidence. It cannot establish outbox provenance on its own. |

1. **New run.** After separate approval, bind a fresh checkpoint durably before its first event. Prefer an immutable metadata record tied to that database under its exclusive owner, with a reviewed compatibility check. Do not rely on filename or latest UI session. Store the same scope in an immutable remote start marker before any event export. Require an exact match after reconnect. Missing remote access does not invalidate the frozen local snapshot.
2. **Continuation.** Reopen the same checkpoint and binding, validate every restored room, source and settings signature. The [Gateway](../src/detection_engine/gateway.py) requires the same source and a continuing origin strictly above every restored room clock. Preserve elapsed seconds, sequence history, pending/dead rows, original incident IDs and predecessor references. Server receipt time and operator wall time are separate from source elapsed time.
3. **Ambiguity.** The radio payload has uint32 sequence and uptime, while CSV drops uptime and has no boot identifier. Rollover, a gap, reconnect or possible restart cannot prove a new acquisition. Do not rotate IDs on such evidence. Hold ambiguous export for reconciliation. Do not infer closure of an active incident. A verified handoff requires a durable predecessor reference or an explicit unresolved state.
4. **Change or finish.** Keep the same mapping through backlog recovery. Close capture with an immutable end marker distinguishing capture completion from sync completion. A changed assignment or independent presentation requires a new binding and database. Drain older rows only under their original binding. Never attach an unbound v1 backlog to a new session automatically.

## Isolation and persistence

- Physical mode requires an approved physical binding and matching `gateway:` source with synthetic false. No physical cloud destination is enabled in this batch.
- Mock serial and generated inputs use dedicated synthetic databases and a demo-only project. Require synthetic true. Reject a physical destination even if a room label happens to match.
- Check `session-replay:` **first**. [Recording replay](../src/detection_engine/recording.py) inherits the recording's synthetic flag, which can be false. Give every independent replay a fresh local database, session IDs and replay-only demo project. Retain links to original evidence. No replay goes to a physical project or triggers external effects.
- Any unknown source, inconsistent stream, mode mismatch or missing binding blocks dispatch. Preserve the checkpoint for review.

[Current delivery](../src/detection_engine/delivery.py) uses store version 1 and fireguard.proposal.v1. The key is SHA-256 of canonical JSON containing schema, [source name, synthetic flag, room], kind and either [elapsed seconds, sequence] or the transition ID. The body has its own SHA-256. No session UUID, receipt time or mapped label may be injected into these existing values. Carry the binding outside the original bytes. Resolve a document at `sites/{site_id}/sessions/{sid}/rooms/{room_id}/{samples|events}/{existing_key}` using the frozen snapshot. Telemetry goes to samples. Incident, severity and health go to events. Equal keys in distinct authorized runs stay isolated. Never change paths to evade a conflict.

## Acceptance gates for future implementation

Exercise one, two and three rooms, duplicates, a fourth restored room, invalid labels and changed mapping. Prove unchanged key/body/checksum after process restart, lost ACK and old backlog recovery. Block reparenting, replay of real recordings into physical mode, ambiguous boot evidence and cross-session incident advancement. Verify an existing unbound checkpoint still loads locally without automatic upload.
