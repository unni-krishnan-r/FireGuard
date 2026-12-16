# D3-T13 | SQLite v2 migration and restoration

16 December 2026 · One active database per acquisition. The backup is an offline recovery snapshot. Production checkpoints were not migrated during this batch.

## Select the correct path

| Starting state | Action |
|---|---|
| New, empty path | Use Gateway `--continuity` or `Config(database=path, continuity=True)`. v2 is created transactionally. |
| Existing v1, keep previous behavior | Omit the flag. Legacy hard-cap semantics remain. |
| Existing v1, switch to v2 | Stop writers and follow the verified upgrade below. Selecting the flag alone refuses v1. |
| Existing v2 | Reopen with the flag, the same settings and continuing source. A v1 reader refuses it. |
| Unknown version, failed integrity check or settings mismatch | Stop. Preserve the files for investigation. No automatic downgrade, deletion or reinitialization. |

## Before migration

1. Stop capture, drain activity and worker threads. Keep the DB, any WAL and associated files together. Never delete WAL files to recover space. Keep private inputs and snapshots out of Git.
2. Confirm the original optical setting and room-state capacity. The CLI accepts the three existing optical values and the original Settings capacity, normally 128. This is separate from delivery slots. For customized Settings use the Python migrate function with the matching Settings object. A mismatched signature aborts.
3. Choose a new local backup path in an existing directory and reserve disk headroom. The migration estimates three times the logical database size plus 16 MiB free on the source, plus one copy if backup shares that volume. It also checks one database plus 16 MiB on the backup volume. This conservative precheck cannot reserve space. Keep additional space for the test restoration, WAL and future acquisition.
4. Use the verified environment. These PowerShell examples run from detection-engine. Paths are examples for an offline synthetic checkpoint with falling optical polarity. Substitute the actual paths and verified settings. Do not infer live sensor polarity from test settings.

~~~powershell
.\.venv\Scripts\python.exe -B -m detection_engine.checkpoint migrate --db generated\session.sqlite --backup generated\before-v2.sqlite --optical falling --capacity 128
~~~

[The migration command](../src/detection_engine/checkpoint.py) performs the backup and its verification **before the schema changes**. It refuses a reused destination. The order of operations is

~~~text
Open original v1 with the existing exclusive owner and original Settings
  -> validate SQLite, rooms, event bodies, keys, checksums and retries
  -> hash canonical logical rows in deterministic order
  -> SQLite backup to a new path including committed WAL content
  -> check integrity, v1 version and logical digest
  -> close, fsync, reopen read-only and check again
  -> write and fsync the .sha256 companion
  -> BEGIN IMMEDIATE
       add metadata and indexes
       populate and compare the original logical digest
       set user_version to 2 last
     COMMIT
~~~

The companion is a SHA-256 over canonical logical data, **not a file hash**. It covers config signature, ordered rooms, pending rowid, key, body, checksum, attempts, due time and dead status. Store both files securely together. A matching digest detects accidental differences. It does not authenticate a person who can change both files.

The upgrade preserves the original v1 envelope and room data. Position starts at the original rowid. Priority derives from kind. Scope derives from stream and room. All old rows, including dead rows, start admitted. The original schema did not record a wall-clock enqueue time, so their reported age starts at migration and is a lower bound. The scheduling counter starts at zero. An existing backlog above a smaller selected limit stays intact until receipts free space.

## Verify restoration to a separate destination

~~~powershell
.\.venv\Scripts\python.exe -B -m detection_engine.checkpoint restore --backup generated\before-v2.sqlite --target generated\restored-v1.sqlite
~~~

The restore command opens the backup read-only, checks v1, integrity and the saved digest, then creates and independently verifies the target. It refuses an existing target or prior SQLite sidecars. To prove application readability before using the copy, open it offline with the original settings and legacy mode. This check does not dispatch events.

~~~powershell
@'
from pathlib import Path
from detection_engine.runtime import Config, Runtime
from detection_engine.settings import Polarity, Settings
cfg = Config(database=Path("generated/restored-v1.sqlite"),
             settings=Settings(polarity=Polarity.FALLING, capacity=128))
with Runtime(cfg) as rt:
    print(rt.store.counts(), rt.health()["active"])
'@ | .\.venv\Scripts\python.exe -B -
~~~

A v1 snapshot predates all work after the upgrade. Do not replace a later live checkpoint with that copy. If new readings, transitions or ACKs occurred, retain both histories and reconcile first. The command does not merge, reparent events, downgrade in place or authorize cloud replay.

## Interrupted migration

- Before the backup and companion validate, leave the original in place and discard no evidence. Retry with unused backup names only after verifying the original.
- On interruption during schema changes, let SQLite recover the original with its WAL present. Verify the version before retrying. An intact v1 can repeat the procedure with a fresh backup name. A committed v2 resumes with continuity enabled.
- If neither validates, stop. Restore a verified v1 snapshot to a separate path and investigate. Never force a version number or bypass settings verification.

## Evidence

The automated suite terminated a disposable migration subprocess after all schema operations and before the version update. Reopening recovered the complete v1 rows, allowed restoration and completed a fresh migration. Other cases covered wrong digest, existing restore target, attempted second upgrade, unknown v3, active incident, pending/dead records, retry metadata and two full-sized migrations.

Both CLI commands were also exercised on temporary copies of six Day 2 synthetic databases under generated. The two d02a-demo and d02b/demo copies and the two d02c/verified copies each contained three rooms. The d02d check and persistent copies each contained two. All six had empty queues. Signatures, room rows and pending contents matched after upgrade and restoration. File hashes confirmed the original six remained unchanged. See [production verification](production-continuity-verification.md) for the exact historical check.
