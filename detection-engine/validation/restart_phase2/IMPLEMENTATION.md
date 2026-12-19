# Operational changes and transition procedure

[Handover](HANDOVER.md) · [Protocol](PROTOCOL.md) · [Acceptance](ACCEPTANCE.md) · [Inventory](INVENTORY.md)

## What changed

All paths are relative to the repository. The implementation is in the working tree. It is uncommitted. No live provisioning, physical testing or deployment was performed.

| Component | Files | Responsibility |
|---|---|---|
| Shared wire definitions | `firmware/libraries/FireGuardCommon/src/FireGuardProof.h`, `RoomProof.h` | Frame widths, floor checks, routing, canonical hex, NVS reservation and readback, latest-only HMAC challenge response. Existing Reading ABI remains checked by `FireGuardCommon.h`. |
| Producer | `firmware/Room1/Room1.ino` | Register the reverse callback on the configured channel. Move work from callback to a bounded command queue. Reserve with Wi-Fi active. Invalidate the previous reading at sample time. Stop sending plain DATA from the node. Preserve acquisition cadence and sensor settings. |
| Gateway | `firmware/MainUnit/MainUnit.ino` | Register reverse peers, validate exact radio type and length, preserve sender and room checks, queue samples and proofs, route bounded serial challenge commands. Forward legacy data for advisory handling. |
| Host serial and CLI | `detection-engine/src/detection_engine/sources.py`, `runtime.py`, `gateway.py` | Retain the legacy mock path. Require enrollment for live capture. Read available serial bytes promptly and write full bounded requests on the same open connection. Stop using a request after disconnect. Surface local freshness and evidence status. |
| Host verification | `detection-engine/src/detection_engine/proof.py`, `restart.py` | Validate byte layout, authentication, sequence, boot and identity. Keep a bounded outstanding proof per room. Evaluate the existing critical rules in an isolated window for evidence routing. Only verified snapshots enter local decisions. |
| Incident lifecycle | `detection-engine/src/detection_engine/monitor.py` | An explicitly verified admission uses strict order and a separate received watermark even for invalid channels. Reset the affected learning run and advisory streak at verified boot. Honor the existing immediate override, preserve active peaks, withhold recovery and learning under unresolved critical evidence. Legacy order remains unchanged for historical tools. |
| Durability | `detection-engine/src/detection_engine/proof_store.py` | Extend the exclusive-owner v2 store into a separate v3 schema. Check binding, keys, policy, frame, cursor, evidence count and row integrity on reopen. No implicit migration or live publishing. |
| Regression | `firmware/tests/host_checks.cpp`, `detection-engine/tests/test_restart.py` | Firmware compile-time bounds and 18 Python cases including actual CLI duplex mock, invalid and historical inputs, downgrade refusal, interruption, corruption, coordinated reset and unresolved evidence. |

## Persistence contract

The host verifies a keyed frame and issues a post-receipt challenge. Before that request can leave the serial owner, critical observations are signaled and committed to `evidence`. Identical bytes are coalesced, with original disposition, first and last observed times, occurrence count, critical flag, unresolved status and checksum. A confirmed critical body becomes verified. A count record detects disappearance of individual evidence rows. The store retains private raw signed data locally. Restrict database and backup access.

A completed proof stages the signed high-water sample in `verified` in the existing room/outbox transaction, resolving its own critical record in that transaction. A failed write terminates the runtime. Reopen validates the frame against the enrolled key, the room and stored tracker position. A context fingerprint binds settings, effective model pin, requested mode, review policy, telemetry interval, registration and key checks. Neither clear-text keys nor outstanding requests are written to the store. Checksums cannot prevent replacement with an internally consistent older image.

The established store retains the elapsed-time-based local event schema. No wire identity is silently injected into its remote consumers. FG3 blocks binding to a remote destination and refuses runtime delivery/status workers. A future exporter needs separately approved epoch-aware identity, receipt, review and replay contracts. The existing v1 recorder cannot encode proof state. FG3 refuses `--record`. Historical recording and replay remain available outside this lane.

## Controlled migration for later approval

**No automatic conversion.** A v1 or v2 sequence and elapsed time cannot establish a prior authenticated boot. Use a fresh path, distinct acquisition and reconciled assignment. The existing checkpoint migration tool remains limited to its old versions. Tests exercised refusal in both directions and a fresh synthetic enrollment. No historical operational store was opened.

1. Obtain controller sign-off on device enrollment, assignment, trust boundary, observation retention, operator ownership and fallback. Verify board and library versions, power and clock behavior, private backups, scope and disk capacity. Stop acquisition and dispatch before changing binaries. Preserve the prior binary, settings, model pin, binding, room clocks, active IDs, pending order and bytes, receipts, retry metadata, shared ledger and authoritative generation floor. Verify closed SQLite snapshots and sidecars independently.
2. Block cutover with outstanding delivery, unresolved critical evidence or active incidents unless an explicit reviewed continuity handoff is available. A new acquisition cannot automatically carry those histories. Do not use this code for an in-place live upgrade.
3. Install compatible host and Gateway receivers before enabling the new producers. Storage and key commissioning require separate authorization. The design expects an existing per-node 32-byte nonzero key under `fireguard3/auth` and a 16-byte little-endian `fireguard3/floor` blob of uint64 and its bitwise inverse. Reserve a verified value strictly above the last trusted generation. Require independent floor reconciliation on restore or replacement. Never provision zero by inference. Never share a key across assignments.
4. The host enrollment file is private, outside version control. It contains only `acquisition_id` and a `nodes` object mapping each registered node alias to its unique 64-character lowercase hex key. No real key file is supplied. Pin the independent approved binding and local-only destination. The live interface requires `--restart-keys`, `--binding`, `--continuity`, a new `--db`, explicit source, port and all registered rooms. Timeout is at most one second. Approved operational use would require separate authorization.
5. Start with mock fixtures, check expected rejections, ensure every configured room has verified coverage and review any outstanding evidence. A reconnect keeps the binding and floor. On process restart continue the same elapsed timeline with an origin strictly beyond saved clocks. Relearning remains visible. A missing store, changed binding, changed key, storage error or unexplained counter regression requires reconciliation.

## Rollback

- Stop on identity mismatch, missing or inconsistent evidence, an unexplained incident transition, persistent degraded coverage, unsupported grammar, storage pressure or a latency breach. Preserve both histories, signed frames, timing context, attempted delivery and logs.
- Before accepting FG3 input, the compatible original software set can resume from its verified original store under the previously approved limitations. The legacy restart defect remains present there. It cannot be presented as equivalent protected coverage.
- After intake, do not point an older reader at v3 or replace its contents with an earlier snapshot. Reconcile all post-cutover evidence and active incident lineage first. Preserve the highest trusted node counter and ledger usage, including across device or laptop restoration. Never erase NVS, silently regenerate IDs, discard newer events or start two owners.
- If safe continuity or rollback cannot be demonstrated, declare coverage unavailable and keep the operational release on hold.
