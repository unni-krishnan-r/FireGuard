# D3-T16 | Binding one acquisition to a session

[Binding](../src/detection_engine/binding.py) supports a site, one Gateway and one to three registered room-to-node assignments. Supply **only** the binding object from a [public synthetic example](../../src/demo-sessions.json) or a separately approved operational record. The checked-in IDs are fixture values for disposable emulators only.

```json
{
  "site": "Campus",
  "environment": "synthetic",
  "gateway": "batch-k",
  "demo_id": "717d5d2a-425b-4ef6-b3e7-3dd511a9124b",
  "acquisition_id": "a8268a37-5b4a-438c-9af3-5ed96565b800",
  "nodes": {"B1-F1-R1":"RN1","B1-F1-R2":"RN2","B1-F2-R3":"RN3"}
}
```

## Local rules

1. Choose a new demo UUIDv4 and a separate acquisition UUIDv4 for each independent presentation. Keep both on continuation. Canonical lowercase hyphenated IDs are required. Use exact site, Gateway and node aliases of 1–48 ASCII letters, digits, underscores or hyphens. Each room has one distinct node. Preserve case and leading zeroes. Complete wire room IDs follow `B<digits>-F<digits>-R<digits>` within 15 ASCII bytes. Duplicate JSON keys and unknown fields are refused.
2. Use `Config(continuity=True, database=fresh_path, binding=binding, ...)`. For a future authorized physical capture, `gateway live` accepts `--binding PATH` alongside `--continuity`, the matching `--source` Gateway alias and the exact set of repeated `--room` values. Use `operational` for physical registration. The operational source is `gateway:<alias>` with synthetic false. The synthetic source is `mock-serial:<alias>` with synthetic true. The existing injected Gateway mock specifically uses alias `demo`. No physical port was accessed in this batch.
3. Inside the existing fresh-checkpoint creation transaction, the canonical mapping is recorded once in `session_binding` alongside the v2 schema. Reopen requires the same binding and settings signature. Restored sources and rooms are checked. Unbound databases cannot acquire a binding on reopen. Bound databases cannot be opened without it. Ordinary unbound v1/v2 behavior remains available. There is no automatic migration or attachment of older rows.
4. Runtime rejects unregistered inputs before detection, counts `registration_rejected` and logs a generic warning. The next valid room continues processing. Keep the original recording if available for operator investigation. A mismatched delivery adapter pauses dispatch and preserves the queue. Continue source elapsed time above the restored room clocks when resuming the Gateway.
5. The registration is a software association. Gateway CSV lacks a RoomNode boot identifier, verified sender identity and node uptime. A reset sequence, gap, repeated value or reconnect cannot prove reboot or authorize a new acquisition. A private provisioning check remains necessary. Keep addresses, hardware headers and credentials outside this registry.

## Emulator boundaries

The [adapter](../src/detection_engine/firestore_emulator.py) accepts a matching synthetic binding only. Its session marker path is `environments/synthetic/streams/{stream}/sessions/{demo_id}`. The stream is the first 16 hex characters of SHA-256 over the canonical pair of source name and synthetic flag. The immutable parent marker records the full binding. Initial access reads it, creates it if absent and compares it on create races. Each new adapter must verify it. A mismatch holds dispatch. The event adapter trusts that verified marker for its lifetime. A privileged out-of-band replacement is outside the demo threat model.

The operator grant path is `operators/{uid}` below the session marker. A legacy stream grant conveys no bound access. The dashboard checks the parent before displaying data. Switching sessions drops the old view and subscriptions. The separate `runtime/current` document repeats the assignment and the indexed event metadata carries the acquisition ID. Original event keys, source identity algorithm, canonical body and checksums remain intact. Legacy unbound receipts remain in their old scope and are not queried by the new viewer.

For a future live release, approve the physical project, immutable provisioning snapshot and operator handoff independently. The prototype does not enforce global UUID uniqueness across unrelated laptop copies, remote end markers, automatic transfer of unresolved incidents, physical publishing or reboot identification. Never use a second writer or clone an active session.
