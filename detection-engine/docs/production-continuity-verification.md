# D3-T13 | Production continuity verification

16 December 2026 · Windows x64, existing Python 3.13.14 virtual environment. The tests used temporary databases, synthetic serial streams and the two approved local emulators. There were no physical ports, boards, live credentials or external deliveries.

## Reproduction

Run each command from the repository root in a separate PowerShell session. The first four commands cover protected local, protected prototype, new focused production and new long Gateway tests. The fifth runs the combined default suite. The last runs both emulator groups using the existing [Batch H setup](firebase-emulator-setup.md).

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --ignore=tests/test_continuity_gateway.py --ignore=tests/test_outbox_v2.py --tb=short
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tools/check_continuity.py
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tests/test_outbox_v2.py
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -s --tb=short tests/test_continuity_gateway.py
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short
~~~

~~~powershell
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py
~~~

## Results

| Group | Passed | Failed | Time |
|---|---:|---:|---:|
| Protected local | 371 | 0 | 35.56 s |
| Protected emulator | 13 | 0 | 2.05 + 0.94 + 1.45 s in three phases |
| Protected Batch I prototype | 16 | 0 | 146.84 s |
| New production runtime, migration and short Gateway | 19 | 0 | 1.91 s |
| New three-hour production Gateway scenarios | 2 | 0 | 142.42 s |
| New v2 Firestore emulator | 2 | 0 | 0.92 s |
| Total distinct cases | **423** | **0** | Separate runs |

The combined default suite passed 392/392 in 174.31 seconds. It overlaps the 371 + 19 + 2 local rows above. The full emulator process took 16.69 seconds, including listener checks, startup, export, intentional outage, import and shutdown. No final pytest warnings. The CLI reported SIGINT during intentional Firestore shutdown and both cycles exited successfully. No protected test or assertion was changed.

### Three-room production path

[The long tests](../tests/test_continuity_gateway.py) bulk-generate a full synthetic v1 telemetry backlog with the original envelope factory. They migrate that backlog, verify a fresh v1 restoration, then run Gateway.capture with the actual live command parser, an injected finite mock serial object and the Batch F scripts. Restored room one's sequence and the host origin advance past the synthetic fixture. Each run has 5,400 two-second intervals per room and one ending diagnostic. Both begin with zero free slots. Falling optical polarity is a synthetic fixture assumption.

| Measure | Mixed incidents | Alternating sensor loss |
|---|---:|---:|
| Admission limit and existing rows | 75,000 | 10,000 |
| Committed readings | 16,200 | 16,200 |
| Deferred telemetry | 16,200 | 16,200 |
| Deferred transitions | 84 | 32,220 |
| New deferred events | 16,284 | 48,420 |
| Active incidents after restart and after drain | 3 | 0 |
| Original v1 DB bytes | 68,587,520 | 9,142,272 |
| Migrated v2 DB bytes | 95,260,672 | 12,677,120 |
| Main DB after capture, bytes | 115,085,312 | 76,832,768 |
| Capture growth after migration, bytes | 19,824,640 | 64,155,648 |
| Sampled WAL maximum in bytes | 4,173,592 | 4,235,392 |
| Backup and migration | 4.989 s | 0.678 s |
| Gateway capture, accelerated | 13.477 s | 15.604 s |
| Local mock drain | 46.945 s | 46.023 s |
| Confirmed mock receipts | 91,284 | 58,420 |
| Outstanding after restart following drain | 0 | 0 |

The tests verified the original prefix digest, every queued key and checksum, the exact serialized body of each mock receipt and an empty queue after reopening. WAL sampling was every 200 logical seconds during capture. Figures exclude backup and restore copies, optional recording and unobserved peaks. SQLite may retain freed pages. Timings are workstation measurements. These uninterrupted Gateway profiles differ from the protected prototype's midpoint restart and repeated warm-up. There were no 3-hour wall-clock runs.

Only the local mock received these large backlogs, in groups of at most 64. They are larger than a single Spark daily write allowance. No cloud throughput, quota, billing or hardware conclusion follows.

### Focused acceptance

[Production tests](../tests/test_outbox_v2.py) directly use Runtime, Store, Gateway and the worker.

- A migrated active incident, room bytes, sequence state, dead row, pending rows and retry timestamps matched before and after. Wrong backup digest, existing restore target, both incompatible reader directions and a future v3 version failed closed. All existing rows survived a lower configured admission limit.
- Disposable subprocesses exited abruptly inside the upgrade, inside local persistence, after local commit and after a confirmed removal with promotion. Reopen restored the correct committed prefix. The upgrade returned to v1, and restoration and re-upgrade succeeded.
- A full four-slot queue retained a critical opening. Even a Gateway restart with all slots dead preserved four terminal rows, the critical checkpoint and four deferred events. Repeated bad sensors held the incident active. A separate varying-input sequence produced open, escalation and close in order.
- Outstanding duplicates remained singletons. Changed local bytes caused rollback. An unadmitted completion, stale snapshot, wrong key and lost ACK could not remove an unconfirmed event. A conflicting or delayed opening held successors. The persisted seven-receipt fairness counter selected telemetry across restart while ordered transition and telemetry subsequences remained intact.
- A failed promotion with and without a worker preserved the committed incident and subsequent input. A failed ACK deletion paused synchronization and retained the record for idempotent retry after restart. One intentionally blocked worker allowed later inputs and returned from a 30 ms shutdown wait within a one-second bound.
- A local SQLite page cap and a test-only trigger requested an extra 256 KiB during event insertion. SQLite raised SQLITE_FULL, rolled back the group and stopped further input. A clean reopen retained the previous four readings and allowed explicit resubmission. No volume was filled. Gateway preflight refused inadequate disk margin. A separate full-queue synthetic recording sealed and passed the session checker.

### Firebase

[The runner](../tools/check_firebase.py) kept the original three protected phases and launched [two extra v2 cases](../tests/firebase_v2_checks.py) in a separate pytest process during the first phase. The first used eight original rows, simulated ACK loss, paused after two attempts, reopened and checked every immutable receipt. The second forced a conflicting opening and checked that later closure remained local and the receiver retained its original. Only the demo project and loopback services were used. Observed emulator TCP listeners were exclusively on 127.0.0.1 and test ports were released after shutdown. Export/import preserved the protected receiver data. This does not establish live durability.

### Development findings

The first test collection failed because the proposed module name collided with the sequence tracker. The new store moved to outbox_v2.py. The original continuity.py has Git blob `8f3d818aa5de5161c11a8b8d70c844767d3abc9f`, equal to HEAD. An initial new emulator fixture used unknown optical polarity and produced no clean closure. The corrected synthetic case explicitly uses the established falling-polarity fixture. Production sensor policy and all protected assertions stayed unchanged.

## Historical CLI check

The following additional compatibility check is outside the 423 pytest cases. All six Day 2 copies passed upgrade and restore, including comparison of original source hashes.

~~~powershell
Set-Location detection-engine
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from dataclasses import replace
import shutil, sqlite3, subprocess, sys
from detection_engine.runtime import Config, Runtime
from detection_engine.settings import Settings, Polarity
def snapshot(rt):
    return tuple(rt.store.db.execute(q).fetchall() for q in (
       "SELECT * FROM config","SELECT * FROM rooms ORDER BY id",
       "SELECT id,body,checksum,attempts,due,dead FROM pending ORDER BY rowid"))
command=[sys.executable, "-B","-m","detection_engine.checkpoint"]
for original in sorted(Path("generated").glob("d02*/**/*.sqlite")):
    assert not any(Path(str(original)+s).exists() for s in ("-wal","-journal"))
    h = sha256(original.read_bytes()).hexdigest()
    with TemporaryDirectory() as folder:
        path=Path(folder)/"copy.sqlite"
        backup=Path(folder)/"snapshot.sqlite"
        restored=Path(folder)/"restored.sqlite"
        shutil.copyfile(original,path)
        cfg=Config(database=path,settings=Settings(polarity=Polarity.FALLING))
        with Runtime(cfg) as rt: before=snapshot(rt)
        subprocess.run(command+["migrate","--db",path,"--backup",backup,"--optical","falling"],check=True,stdout=subprocess.PIPE)
        with Runtime(replace(cfg,continuity=True)) as rt: assert before==snapshot(rt)
        subprocess.run(command+["restore","--backup",backup,"--target",restored],check=True,stdout=subprocess.PIPE)
        with Runtime(replace(cfg,database=restored)) as rt: assert before==snapshot(rt)
    assert h==sha256(original.read_bytes()).hexdigest()
    print(original, len(before[1]),len(before[2]), "verified")
'@ | .\.venv\Scripts\python.exe -B -
exit $LASTEXITCODE
~~~
