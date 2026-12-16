# FIREGUARD_DAY_3_BATCH_C_REPORT

16 December 2026 · D3-T04 · Controller review pending

## Executive summary

C01 is corrected within one MockBackend instance. A reused key with different
content now receives a terminal negative ACK. The original receipt stays
intact and the existing sender retains the conflicting row for reconciliation.
The complete offline suite passed 322 tests. No durable receiver was added.

The protected 0.2.0rc1 commit is `82a552ff309d6a68728fae049f240e05eca5150d`.
The checkout was already on main at `be00629798043190222220ef0034cf659b8f257e`
(Day 3 part 1), its direct child adding only the nine Batch A and B files.
The pre-change suite reproduced the 318-test baseline.

## C01 implementation and behavior

[MockBackend.send](../src/detection_engine/delivery.py) uses the existing
encode function to compare the full envelope as sorted, compact JSON.
The first accepted envelope is decoded into a detached JSON snapshot.
This prevents subsequent caller changes to nested input fields from rewriting
the receipt. The simulated transport failure branch still runs first.

| Input | Before | After |
|---|---|---|
| New valid event | Positive ACK, original object retained | Positive ACK, detached snapshot retained |
| Identical retry including reordered JSON properties | Positive ACK | Positive ACK, no replacement or repeated effect |
| Same key, different content | Positive ACK, second body silently discarded | Matching key, accepted=false, retryable=false, first body preserved |
| Simulated transport failure | Retryable failure | Unchanged |
| Lost ACK or wrong key | Sender retains and retries | Unchanged |

No change to key generation, envelope serialization on disk, schema, SQLite
transactions, retry policy, detector, thresholds, rule authority or ML policy.
The existing sender updates attempt, deadline and dead status on a terminal
response. It preserves ID, serialized body and checksum. No rows were migrated.

## Acceptance evidence

The [Batch A regression](../tests/test_day3_contract.py) retains the original
4095 and 320 same-coordinate pair and now requires terminal rejection of the
second message. Four additional cases passed.

| New case | Verified result |
|---|---|
| Snapshot isolation and reordered retry | Nested caller mutation conflicts, original snapshot stays unchanged, equivalent retry succeeds. A fresh receiver has no prior record. |
| Simulated transport failure | First send is retryable with no receipt. Retry succeeds. |
| Lost reply after first acceptance | Conflicting second sender's row survives restart as dead. First sender retries unchanged after backoff and succeeds once. |
| Incorrect positive ACK key | Original row survives restart. The conflicting row remains dead and the later matching ACK deletes only the original pending row. |

The two restart cases use independent temporary sender databases and the
same live mock. Batch B's durable SQLite reference remains test-only.

## Commands and results

Run each line independently in PowerShell from the repository root using
the existing interpreter. Times are reported by pytest.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_day3_contract.py tests/test_day3_identity.py
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

| Run | Passed | Failed | Duration |
|---|---:|---:|---:|
| Before correction | 318 | 0 | 14.03 s |
| Focused contract and identity suites | 43 | 0 | 0.70 s |
| After correction, full suite | 322 | 0 | 15.54 s |

All exited 0. No pytest warnings, skips or errors were reported.
The focused tests are included in the final count.

### Existing checkpoint compatibility

A separate check took 0.053 s and exited 0. The Day 2 C demo restored
three rooms. Day 2 D check and persistent restored two rooms each. All
three had user_version 1 and zero pending or dead rows. The copies' SQL
dumps matched before, during and after Runtime restore. SHA-256 hashes
of the originals were unchanged. Queued and dead row preservation was
verified on the disposable sender databases above.

Exact PowerShell command from the repository root

~~~powershell
Set-Location detection-engine
@'
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
import sqlite3, tempfile, time
from detection_engine.runtime import Runtime, Config
from detection_engine.settings import Settings, Polarity
start = time.perf_counter()
with tempfile.TemporaryDirectory() as root:
    for name in ("d02c/verified/demo/state.sqlite", "d02d/check.sqlite", "d02d/persistent.sqlite"):
        src = Path("generated") / name
        assert not any(src.parent.glob(src.name + "-*"))
        digest = sha256(src.read_bytes()).digest()
        db = copyfile(src, Path(root) / src.name)
        assert sha256(db.read_bytes()).digest() == digest
        with closing(sqlite3.connect(db)) as con:
            before = list(con.iterdump())
            assert con.execute("PRAGMA user_version").fetchone() == (1,)
        with Runtime(Config(database=db, settings=Settings(polarity=Polarity.FALLING))) as rt:
            assert list(rt.store.db.iterdump()) == before
            print(name, len(rt.monitor.rooms), rt.store.counts())
        with closing(sqlite3.connect(db)) as con:
            assert list(con.iterdump()) == before
        assert sha256(src.read_bytes()).digest() == digest
print("3 copies OK, %.3fs" % (time.perf_counter() - start))
'@ | .\.venv\Scripts\python.exe -B -
~~~

## Firmware and historical records

No Room1.ino, sanitized Main Unit sketch or newly supplied historical sensor
record was located in the workspace. Firmware hashes and build readiness
remain pending. No firmware was recreated, compiled or flashed. Existing
fixtures and generated demo data were excluded from real measurement
analysis. Both Day 2 D session files explicitly declare synthetic input.
Real reading counts, malformed lines and sequence gaps remain unknown.
No missing readings were imputed. No hardware or external service was used.

## Git status and file inventory

| File relative to detection-engine | Change |
|---|---|
| src/detection_engine/delivery.py | Only MockBackend.send changed |
| tests/test_day3_contract.py | Authorized defect assertion, ACK import and four new cases |
| docs/day3-batch-c.md | New untracked report |

The tracked diff against the starting HEAD contains two files, 75 insertions
and 4 deletions. The untracked report is excluded from those numbers.
All other Batch A and B files remain unchanged. Git warned that LF will
be converted to CRLF on the next Git touch of the two edited files.
No whitespace errors, staged changes, commit or push.

~~~powershell
git --no-optional-locks status --short --branch
git rev-parse HEAD
git diff --stat
git diff --check
git diff --cached --stat
~~~

## Remaining limitations and recommended next task

The mock retains receipts only in process memory for its own lifetime.
It does not keep a durable conflict log, verify device identity or protect
against direct edits to its public received dictionary. A new receiver can
accept a previously conflicting key. The unchanged v1 identity can still
collide across independent acquisitions. This correction detects conflicts
when the original receipt is present. It cannot recover earlier discarded
messages or prove remote exactly-once delivery.

Recommended next task is a controller and Member 2 review of durable receipt
retention, conflict reconciliation and session identity before authorizing
further implementation. Request the two firmware sources and original sensor
export for separate intake when available. No further work started.
