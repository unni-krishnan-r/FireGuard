# D3-T12 | Local detection continuity evidence

16 December 2026 · Isolated feasibility assessment. The deployed behavior has **not** changed. [Transaction proposal](storage-exhaustion-design.md) · [Controller report](day3-batch-i.md)

## Decision and alternatives

| Option | Effect during a prolonged outage | Assessment |
|---|---|---|
| Increase the outbox or reserve a few critical slots | Delays failure. Eventually blocks another incident, especially when all slots are dead. | Keep current limits. |
| Drop, overwrite, or disable telemetry automatically | Creates unrecoverable gaps and can change the original evidence. | Rejected. |
| Use recording and regenerate later | Requires a complete recording, original context and stable event identity. Incomplete captures may be unsealed. | Useful for diagnosis only. |
| Save only the latest room state, then enqueue separately | A crash can lose an opening, escalation or closure after local commit. | Rejected. |
| Dedicated database, service or independent spool | Adds recovery, locking and consistency work on the same device. | Unnecessary at this scope. |
| One pending table with explicit deferred state | Room and original bytes commit together. Eligibility for sync can wait. Existing primary key covers both states. | Recommended for a gated implementation. |

[Recorder](../src/detection_engine/recording.py) flushes an observation before processing and a decision afterwards. It fsyncs and seals both streams at successful completion. Failure can leave an unmatched observation, an incomplete marker or no marker at all. [Gateway replay](../src/detection_engine/gateway.py) checks the seal, uses a distinct replay source and requires a new destination database. It cannot automatically restore live pending identities. Checkpoint restoration preserves an active incident and sequence history but intentionally cold-starts learned state. Recover the exact export bytes from SQLite.

## Isolation and test method

The [candidate store](../tools/continuity_prototype.py) and [acceptance lab](../tools/check_continuity.py) are outside src and the default pytest path. Run explicitly in a separate process. The helper briefly substitutes the test Store constructor and version check in that process only. It uses the original runtime, room serializer, v1 envelope generator, validation, ACK handling and background worker. It stages rows before invoking the original room-only commit inside the same transaction. The proposed production implementation should make the transaction explicit and remove the test substitutions. Never pass an owner database to this lab.

The workload reuses [Batch E samples](../tools/offline_capacity.py) with synthetic falling polarity. Each test first constructs a full synthetic v1 telemetry queue with production envelope identities and a matching final room sequence. It is a bulk backlog fixture, not an earlier measured session. The fixture is migrated on a temporary path. Three rooms then provide a reading every two logical seconds for 5,400 ticks each. Elapsed time and room one's sequence continue after the seed. The worker is absent during the outage. At 90 minutes the runtime closes and reopens. At 180 minutes it restarts again before recovery. Actual prototype time excludes the simulated time advance.

The tests compare ordered SHA-256 digests of key, body, checksum and retry/dead state before and after reopening and verify the original backlog prefix separately. The mock receiver hashes each canonical receipt in order. It frees one telemetry slot before transitions take priority, then drains remaining telemetry in order. Each synchronous drain call accepts up to 64 rows. No cloud quota or network throughput is simulated. The smaller background case separately verifies the original one-in-flight worker, shutdown and budget suspension.

## Failure evidence

| Scenario | Observed |
|---|---|
| Four telemetry slots full, immediate critical reading | Original rows intact. One telemetry and three transition rows deferred. Critical incident and sequence 5 restored. First freed slot went to incident, followed by severity and health before remaining telemetry. |
| Open, escalate, close, then 20 alternating missing/available inputs | All three actions preserved in sequence for one incident ID. No active incident after restart. All 28 further telemetry events retained. |
| Stuck sensors | A constant-value trial failed the initial closure assertion. The monitor correctly held CRITICAL. Varying the synthetic input tested clean recovery and a separate fixed-input regression verified the hold. Production logic unchanged. |
| Pending and dead v1 rows | IDs, canonical bodies, digests, attempts, due and dead status unchanged after migration. Retry delay honored. A v1 reader refused the v2 fixture. |
| All slots dead | No slot reclaimed automatically. Four dead rows, a durable critical incident, three deferred transitions and one deferred telemetry row survived restart. Review required for delivery. |
| Interrupted upgrade | Injected SQL abort left the original six-column v1 pending table, version and original row intact. |
| Abrupt process exits | Disposable child exited after event inserts before room write, after local commit, and after one confirmed ACK plus promotion. Parent reopened the WAL and verified quick_check and the complete committed prefix in each case. |
| Duplicate, wrong ACK and remote C01 | Identical local reinsertion added nothing. Changed local bytes rolled back. Wrong ACK retained the row. A lost reply retried without duplicate mock effect. Changed remote content retained the first receipt and the conflicting sender row as dead. |
| Failed promotion | Injected abort during the update left all four rows deferred, with the committed incident intact after restart. |
| SQLite full | [max_page_count](https://www.sqlite.org/pragma.html#pragma_max_page_count) capped only the disposable DB at its existing size. A test trigger requested a 256 KiB blob during the room write. SQLite returned SQLITE_FULL. No volume was filled. Runtime signaled persistence_error and refused more input. The last committed sequence remained 4, without the uncommitted incident. On clean reopen, explicit resubmission of the known synthetic fifth reading succeeded. |
| Graceful shutdown | Two-attempt budget paused the original worker with six rows left. A second runtime recovered those six. All eight original bodies matched mock receipts. |

This exercises SQLite allocation failure, not power loss, hardware failure, operating-system volume exhaustion or an fsync failure. A physical disk shortage can also prevent WAL growth, checkpointing, recording, logging or a shutdown marker. Never delete the WAL to make space. Preserve a consistent backup and reconcile exact inputs before resuming.

## Historical copy check

Six existing Day 2 synthetic v1 databases had no WAL or rollback-journal sidecar, matching falling-polarity configurations and empty queues. Only temporary copies were migrated. All six reopened as v2 with unchanged room rows and original source-file hashes. Nonempty and dead cases were covered separately by generated fixtures. This is compatibility evidence for these files only.

~~~powershell
Set-Location detection-engine\tools
@'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from dataclasses import asdict, replace
import json, shutil, sqlite3
from check_continuity import config, candidate, rows, Settings, Polarity, fingerprint, encode
for original in sorted(Path("../generated").glob("d02*/**/*.sqlite")):
    assert not any(Path(str(original)+s).exists() for s in ("-wal","-journal"))
    h = sha256(original.read_bytes()).hexdigest()
    with TemporaryDirectory() as folder:
        cfg = config(Path(folder))
        shutil.copyfile(original, cfg.database)
        db = sqlite3.connect(cfg.database)
        sig = db.execute("SELECT signature FROM config").fetchone()[0]
        rooms = db.execute("SELECT * FROM rooms ORDER BY id").fetchall()
        pending = db.execute("SELECT * FROM pending ORDER BY rowid").fetchall()
        db.close()
        matches = [Settings(polarity=p) for p in Polarity if
                   fingerprint(encode(asdict(Settings(polarity=p)))) == sig]
        print(original, len(rooms), len(pending), [s.polarity.value for s in matches])
        if matches and all(json.loads(row[1])["key"][1] for row in rooms):
            for _ in range(2):
                with candidate(replace(cfg,settings=matches[0])) as rt:
                    assert rows(rt)==pending
                    assert rt.store.db.execute("SELECT * FROM rooms ORDER BY id").fetchall()==rooms
            print("copy migrated and reopened")
    assert sha256(original.read_bytes()).hexdigest() == h
'@ | ..\.venv\Scripts\python.exe -B -
exit $LASTEXITCODE
~~~

## Three-room results

| Measure | Mixed incident workload | Repeated sensor loss |
|---|---:|---:|
| Initial synthetic v1 rows, all admitted after migration | 75,000 | 10,000 |
| Readings committed in 180 simulated minutes | 16,200 | 16,200 |
| New deferred telemetry | 16,200 | 16,200 |
| New incident / severity / health | 18 / 39 / 36 | 0 / 16,020 / 16,020 |
| Total newly deferred | 16,293 | 48,240 |
| Active incidents after capture and after drain | 3 | 0 |
| Capture processing time, both halves | 9.789 s | 12.178 s |
| Main DB bytes before migration | 68,603,904 | 9,154,560 |
| Main DB bytes after capture and reopen | 87,265,280 | 65,560,576 |
| Growth including migration and indexes, bytes | 18,661,376 | 56,406,016 |
| Sampled WAL maximum during capture, bytes | 4,185,952 | 4,218,912 |
| Verified ordered mock receipts | 91,293 | 58,240 |
| Mock drain duration | 54.975 s | 45.564 s |
| Remaining admitted / deferred / dead in these two runs | 0 / 0 / 0 | 0 / 0 / 0 |

The mixed run contained nine openings, three escalations and six closures. Sequence and active-state checks survived restart. The repeated-loss script uses Batch E's two warm-up periods and a midpoint restart, so its counts differ from Batch F's uninterrupted Gateway test. WAL sizes were sampled every 100 logical ticks and at segment end. They exclude migration and drain peaks. Main database growth is not an upper bound. SQLite pages may remain allocated after deletion.

The separate ordered digests matched on both sides of each drain. Each includes every key, canonical body and checksum. The tests independently checked counts and a clean reopen after drain.

- Mixed SHA-256 `9accf7e27dc4a0c4d2a7d3275482e53091225ed533dac269b896c3809a05c86a`
- Repeated loss SHA-256 `58c2587e50fd91ca387038959631279df2a0ea88642b2762cf61f44745884fa4`

These measurements include neither a 180-minute wall-clock session nor actual cloud recovery. Production dispatch remains subject to the configured budget, SDK deadlines, total project usage and available quota. The synthetic runs do not demonstrate single-day cloud clearance. No large workload was sent to Firebase. The protected 13 emulator tests exercised the original delivery path separately.
