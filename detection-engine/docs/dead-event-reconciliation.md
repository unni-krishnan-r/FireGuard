# D3-T14 | Read-only reconciliation

Use the installed engine environment from the repository root. Supply a **closed, checkpointed, stable** SQLite file, preferably an operator-approved snapshot. Stop the sender normally before inspecting. Keep the original database and its sidecars together. Never delete a WAL, SHM or journal to force this tool to run.

```powershell
.\detection-engine\.venv\Scripts\python.exe -B -m detection_engine.reconcile --db "PATH_TO_CLOSED_CHECKPOINT"
.\detection-engine\.venv\Scripts\python.exe -B -m detection_engine.reconcile --db "PATH_TO_CLOSED_CHECKPOINT" --json
.\detection-engine\.venv\Scripts\python.exe -B -m detection_engine.reconcile --db "PATH_TO_CLOSED_CHECKPOINT" --receipts "PATH_TO_PRIVATE_RECEIPTS_JSON" --json
```

[Implementation](../src/detection_engine/reconcile.py) uses SQLite URI read-only and immutable flags, query-only mode, disabled trusted schema and a read transaction. It checks sidecars and file identity, size and modification time before and after inspection. Immutable access relies on the operator keeping the file quiescent. It does not lock a concurrent writer. Use only trusted local checkpoints. Missing files, sidecars, unsupported versions, failed integrity or validation checks and malformed matching evidence cause exit 2. A completed report returns 0 even when intervention is required. No runtime, worker, promotion, retry, deletion, migration or network call is involved.

## Reading the report

- `counts` separates pending, deferred and dead rows. Blocked and conflicting rows overlap these categories. `events` contains one entry per outstanding identity with room, stream, kind, action, local checksum, retry metadata, receipt comparison and blocker key. The text view highlights exceptional rows. JSON output size and report memory grow with the backlog.
- In v2 the first earlier dead non-telemetry event in a stream and room fences subsequent non-dead transitions in position order. `blocked_incidents` counts the incident subset, including closures. Dead telemetry consumes capacity but sets no transition fence. Normal retry delays and admission limits are separate. V1 lacks the v2 fence and deferral metadata.
- `failed_attempts` counts persisted unsuccessful deliveries. `stored_due` is the raw scheduler value, normally Unix seconds for the worker. A dead row has no scheduled retry even when the field is populated. Pauses without an applied acknowledgement can leave this count unchanged. The store retains neither per-attempt history nor a definitive last failure code. Terminal rejection and exhausted retries are both possible. Check sender logs and adapter status for additional evidence.
- `oldest_outstanding_age_s` measures wall time since the oldest v2 staging timestamp, clamped at zero. For migrated rows it measures time since migration, a lower bound. Empty and v1 stores report null. Source elapsed time cannot establish queue age.

## Checking an identity

One primary key admits one local body. Attempts to stage conflicting content roll back. A dead row by itself cannot prove C01. If separately authorized, supply a private JSON object keyed by original document ID, each value containing the exact Firestore `body` string and `checksum` string. Preserve the canonical bytes. Use an export from the same trusted environment and stream. No export is performed by this command.

For each local key, `unverified` means no matching receipt was supplied. `identical` means the body agrees. `conflict` means the same embedded key has different content with a valid checksum. Invalid matching checksums or mismatched embedded keys stop inspection. A checksum alone does not authenticate an export. Unmatched remote rows are outside scope. Keep exports and reports out of Git.

Preserve both versions and the checkpoint, record the affected successors, check access, connectivity, capacity and delivery logs, then request controller disposition. Even an identical receipt does not authorize local deletion. Never synthesize a closure, change keys or bypass a predecessor.

[Four tests](../tests/test_reconcile.py) cover v1 and v2 retries after a wrong ACK, CLI JSON, missing and active checkpoints, synthetic receipt equality and conflict, invalid checksum, deferred closure blocking and unchanged file bytes, timestamp and directory contents.
