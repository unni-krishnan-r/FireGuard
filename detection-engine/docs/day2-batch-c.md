# FireGuard | Day 02 Batch C execution report

15 December 2026 | Member 1 | Offline runtime and persistence

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

[Machine-readable measurements](day2-runtime-results.json) |
[Operator recovery guide](runtime-recovery.md) |
[Member 2 handover](member-2.md)

## A. Executive summary

A second runtime could overwrite an active critical incident in SQLite.
Exclusive ownership now prevents that failure. Interrupted commits stop
processing before any later row can be published. Startup checks reject
damaged checkpoints and retry metadata. ACK validation, adapter exception
handling and diagnostics were strengthened. The existing rule thresholds,
forest and review policies are unchanged. All 263 regression tests passed.

The final 15-room volume measurement processed 20,880 delivered observations
per mode at 2,054.1 rules-only and 1,925.5 hybrid observations/s. The endurance
workload recovered from 54 mock delivery failures per mode. No pending or
dead events remained. These are accelerated local software results.

## B. Starting state

D:\rep\FireGuard on main, HEAD `1d66441a005dd34ddea26800afffbd2b14c199d5`.
The starting tree contained eight modified and twelve untracked files from
A/B. No staged changes were made. Existing .venv Python 3.13.14, pip check
clean and 209 tests passed in 5.33 s. Reviewed the Day 01, A, B, release
and Member 2 notes. No model training or evaluation-set scoring was repeated.

## C. Preservation

Verified pre-B source.zip at generated/backups/D02B-20261215-155236 against
`e3572942537ec464f4b30e87c6ca851a9864cf443c44f3255c4a9e2ca28cd35f`.
Its 58 members matched the manifest on isolated restoration. Six members
had since changed as expected from B.

The [post-B snapshot](../generated/backups/D02C-20261215-161313/source.zip)
and [manifest](../generated/backups/D02C-20261215-161313/SHA256SUMS) are
local and ignored. Archive SHA-256 is
`c3e9cd84f11a95c7815da30391fe4a0082a7b6c5f6d95f9ee4c8791c132ce8c3`.
Manifest SHA-256 is
`603a6ef1f34ac0e00aa5cf1c43886771b0fd1c46c77d968d53829b4753327926`.
A Python zipfile allowlist extended the B inventory with the new source,
tests, documentation, summary tool, generated/d02b JSON reports and data
partitions. Both ZIP lists, CRCs and extracted file digests were checked in
fresh TemporaryDirectory instances. All 83 post-B members passed. No live
database, environment, credential directory or cache was included. Rechecking
the manifest after implementation found only the seven intended prior-file
edits. Historical model and evaluation hashes were unchanged.

## D. Runtime architecture

* sources.py performs finite connection attempts. stream.py frames bounded
  ASCII lines and validates measurements independently. pipeline.py offers
  separate in-memory replay. lab.py dispatches local commands. No CLI path
  connects to physical equipment.
* Runtime is a single ordered consumer with a bounded deque. A reading
  advances Monitor.observe. A missing delivery advances Monitor.tick without
  fabricating sensor values. Continuity, features, baseline and incident
  lifecycle are keyed by source and room. The advisor reads the snapshot
  and cannot write the rule state.
* A published snapshot generates zero or more provisional envelopes.
  Store commits a room checkpoint and those envelopes together. A separate
  synchronous drain sends to an injected adapter and records the outcome.
  No background workers or network transport were introduced.

## E. Confirmed defects

The first 32 new probes against the unchanged implementation yielded
**22 failures and 10 passes**. These failures were separate from the clean
existing 209-test baseline. The severity ratings describe prototype risk.

| Risk | Reproduction and impact |
| --- | --- |
| High | Open A and B on the same empty store. A commits critical gas, then B commits its stale room view. Reopen returned zero active incidents with four envelopes still pending. |
| High | Raise KeyboardInterrupt during the first commit of a queued pair. Context exit continued flushing after in-memory mutation, allowing a later checkpoint to bypass the failed write. |
| High | A producer yielded a critical observation then raised OSError before a batch flush. The accepted prefix was lost. |
| High | A structurally invalid but rechecksummed incident ID, inconsistent sequence history or malformed retry metadata could pass startup. A malformed ACK with accepted true and a nonboolean retry field could delete an event. |
| Medium | Unexpected ordinary adapter exceptions escaped without recording a retry. INSERT OR IGNORE silently accepted differing payloads under one pending key. |
| Medium | Directory or overlapping paths and excessive resource settings passed construction. An immediate empty serial read could spin. |
| Medium | After stricter restore checks, a Boolean elapsed time still entered a critical checkpoint and made the next open fail. Reproduced in a temporary store and fixed before final measurements. |

## F. Corrections

Reserve exclusive SQLite ownership for the lifetime of an instance. Use a
500 ms busy timeout. Acquire the database after model initialization and
release handles even on interrupted startup. Protect failed processing from
later flushes. Remove queue entries after successful processing. Drain a
producer's accepted prefix on source failure. Keep failures visible and
propagate the original error when cleanup succeeds.

Validate canonical checkpoint JSON, required fields, finite timestamps,
incident format and activity, sequence sets, envelope identity, supported
states and retry bounds. Distinguish re-enqueue of the identical pending
payload from a conflicting key. Add an index on pending(dead), with no
destructive table migration. Require typed acknowledgments. Track attempts,
retries, acceptance, failures, malformed ACKs and terminal outcomes.

## G. SQLite and transactions

Tests checked WAL, synchronous FULL, sole-owner contention, release and
reopening. A second owner now times out instead of gaining a stale writer.
The transactional room replace, envelope inserts and outbox limit check
commit or roll back as a unit. An exact pending duplicate preserves its retry
state. Conflicting content raises and rolls back. Failed ACK deletion leaves
the key available for reconciliation.

Schema user_version stays 1. Startup verifies settings signature and quick
check. It creates the index if absent after restoration checks. An index-free
version 1 test database retained the same critical ID and pending rows across
eight opens. A disposable copy of the actual B demo restored three rooms,
zero active, zero pending and zero dead. The original file hash was unchanged.
Exclusive access also prevents concurrent inspection. Stop the owner first.

Before indexing, EXPLAIN QUERY PLAN showed a pending scan. On an isolated
in-memory table with 9,999 dead rows ahead of one live row, 500 oldest-live
lookups took 90.70 ms. The same loop after adding the status index took
0.73 ms with an indexed search. This is a targeted lookup test. Full-path
measurements below include index maintenance. No durability reduction,
write skipping or transaction batching was used.

## H. Restart and incident integrity

Clean restart preserved a WARNING ID, escalated that incident to CRITICAL
and retained one open, one escalation and one close. Three pre-stop clean
samples did not count on restart. Four fresh qualifying observations were
required. Missing data and outage tests held the active ID.

Six subprocess cases used the project interpreter and independent pytest
databases. Each verified child exit code 73 from os._exit, bypassing normal
cleanup. SQLite trace callbacks injected exits at transaction boundaries.

| Cut point | Verified on reopening |
| --- | --- |
| After normal learning | Sequence head 21 restored. Learned NORMAL became UNKNOWN with a cold baseline. |
| After room write, before first pending insert | Prior head, critical ID and all previous outbox rows survived. |
| After a successful second commit | Head advanced and additional pending health evidence survived with the same incident. |
| After offline transition | OFFLINE and critical identity persisted. An unavailable return did not close it. |
| Inside mock send before ACK | Same pending keys and payloads replayed in order. |
| After local ACK delete, before COMMIT | Delete rolled back. The same logical key remained deliverable. |

Controlled process exits exercise crash recovery. They do not establish
power-loss durability, hardware flush behavior or remote transactional effects.

## I. Corruption and storage failures

Verified incompatible versions, corrupted bytes, wrong settings and checksums,
missing fields, malformed IDs, invalid severity/health, Boolean and inconsistent
times, duplicate or orphan sequence history, malformed pending transition and
invalid attempts/due/dead flags. Rejected startup releases the database lock.
No automatic reset, deletion or invented NORMAL state occurs.

PRAGMA query_only simulated read-only writes and ACK deletion. Limiting a
disposable database to its current page count triggered actual SQLITE_FULL
without exhausting disk space. The failed write left no open transaction.
Reopen retained the prior sequence head, critical severity and pending rows.
An operator must resolve permissions, disk budget, lock contention or corrupt
files, then reconcile and replay. See the [runbook](runtime-recovery.md).

## J. Capacity and bounded state

Default room capacity 128, history window 32 readings over 20 s, baseline 60
admitted rows, continuity window 64 plus head, advisory streak at most two
or three. Runtime rejects settings above 4,096 for room count, window count
or baseline count. Queue size defaults to 64 (maximum 4,096), pending limit
10,000 including dead rows (maximum 1,000,000). These are individual guards,
not a guarantee that all maxima can be combined within a given RAM budget.

A three-context test used two source identities and two room labels. Across
179 updates per secondary context, the first critical incident stayed active,
histories stayed bounded and a fourth context stopped admission. Another
56 unknown labels could not grow the stopped runtime. Reopen retained all
three contexts and exactly the original active ID. No active eviction occurs.

## K. Outbox and backpressure

Manual submission returns false at capacity. Bulk consumption flushes then
retries that item. Queue pressure counts are flushes rather than radio losses.
A full outbox rolls back the entire current sample. Admission then stops.
Critical input must be replayed from a retained source after reconciliation.

Delivery is an **at-least-once attempt strategy with bounded retries**.
A matching positive ACK permits removal. A retryable failure defers the
oldest live row. The next eligible calls are at +1, +2 and +4 s from successive
failures. Wrong-key, malformed and lost ACKs and adapter exceptions retain
the row. Tests covered delayed ACKs, three failures across restart followed
by acceptance, terminal rejection, exhaustion and persistent dead rows.
Terminal rows are visible and later live messages can pass them. There is no
claim of guaranteed or exactly-once delivery. A receiver needs durable
deduplication. The in-memory mock loses its own history when it exits.

## L. Lifecycle, configuration and diagnostics

The runtime rejects unsupported modes, inappropriate limits, invalid elapsed
times, invalid source identities, invalid heartbeat rooms and directory or
model-conflicting database paths. Missing or incompatible model loads still
fall back to rules. Hybrid default remains original. The persistent option
and the existing research option remain selectable. No decision threshold,
feature or model file changed.

Startup logs restored and active room counts. Counters and bounded event
categories expose malformed/invalid telemetry, queue pressure, source
activity and exhaustion, sensor health changes, fallbacks, storage failures
and delivery outcomes. A failed instance reports failed status without
presenting provisional room health as committed. Cold health inspection
omits live-only status. Logs avoid raw samples, adapter exceptions and paths.

A mock immediate-empty source completed 30 empty reads in 1.515 s of wall
time and 0.015625 s process CPU. The read guard waits up to 50 ms minus time
already spent blocking, bounded by the configured timeout. Disconnect retries
still sleep between attempts. Mock tests checked truncated-frame reset, reopen,
finite exhaustion, final close and closing the producer on processing failure.
No real serial port was opened.

## M. Integrated benchmark method

[Harness](../tools/runtime_bench.py) and [complete measurements](day2-runtime-results.json).
Windows 11 build 26300, Intel64 family 6 model 189 stepping 1, eight logical
CPUs, 33,873,780,736 bytes RAM, Python 3.13.14, SQLite 3.50.4 and psutil 7.2.2.
Separate process and disposable database per mode and stage. Falling profile,
offline-experimental-1, original hybrid gate, queue 64, outbox 10,000 and
telemetry sampled when sequence is divisible by 50. Hybrid used the unchanged
trusted model below. The default unsampled runtime setting remains intact.

Each block has 120 ticks per room, 2 s virtual cadence, seed 35001 plus
zero-based block index, continuous elapsed time and sequence numbers. Each
mode uses the same schedules. Smoke uses normal, fire_outage and saturation.
Representative uses all 15 original families. Volume repeats those families
12 times. Endurance runs 36 blocks of normal, fire_outage, saturation,
fire and loss. Every block drains to a local mock. Endurance alternates one
and two transient failures before successful virtual-time retries.

Run time includes stimulus generation, framing, parsing, validation, the
bounded queue, continuity, causal features, baselines, rules, fusion,
advisory scoring where enabled, incident logic, SQLite checkpoint and outbox
transactions, mock sends, ACK deletes and instrumentation. Checkpoint timing
includes serialization and inserts inside Store.commit. Drain time includes
outbox reads, mock handling, ACK writes and count checks. Initialization
includes model load and database setup. Total is initialization plus timed
run plus close. Interpreter startup, post-run accounting, reopen verification
and report writing are excluded. Latencies are nearest-rank per-reading
Runtime.process durations. They exclude queue residence, upstream generation,
decoding and subsequent delivery. Peaks are Windows process peak working sets
including the mock, Python allocations and timing buffers. No network,
physical radio, hardware acquisition, real transport waiting or real backend
was included.

## N. Final measurements

Every delivered observation was processed. Rejected rows, inference failures,
final pending rows and dead rows were zero in all eight runs. Differences
between scheduled and processed counts are scripted withholding. Peak input
queue depth was 64 in every run. All databases passed the reopen checks.

| Stage / mode | Rooms | Sched. | Processed | Init ms | Run s | Total s | Rows/s | Peak MB | p50 / p95 / p99 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| smoke-rule | 3 | 360 | 342 | 6.54 | 0.162 | 0.170 | 2106.4 | 40.99 | 0.404 / 0.606 / 0.698 |
| smoke-hybrid | 3 | 360 | 342 | 11.75 | 0.189 | 0.202 | 1809.0 | 47.30 | 0.470 / 0.698 / 1.049 |
| representative-rule | 15 | 1800 | 1740 | 7.38 | 0.824 | 0.833 | 2111.8 | 41.80 | 0.403 / 0.595 / 0.903 |
| representative-hybrid | 15 | 1800 | 1740 | 11.53 | 0.880 | 0.893 | 1976.3 | 47.15 | 0.439 / 0.618 / 0.847 |
| volume-rule | 15 | 21600 | 20880 | 6.11 | 10.165 | 10.173 | 2054.1 | 47.54 | 0.423 / 0.596 / 0.832 |
| volume-hybrid | 15 | 21600 | 20880 | 10.03 | 10.844 | 10.856 | 1925.5 | 48.59 | 0.460 / 0.631 / 0.851 |
| endurance-rule | 5 | 21600 | 19440 | 6.08 | 9.383 | 9.391 | 2071.8 | 48.78 | 0.411 / 0.578 / 0.748 |
| endurance-hybrid | 5 | 21600 | 19440 | 11.58 | 10.287 | 10.300 | 1889.8 | 49.68 | 0.457 / 0.630 / 0.850 |

| Stage / mode | Commits | Commit s | Drain s | Final / growth KiB | WAL KiB* | Inferences | Peak pending | Unique ACKs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| smoke-rule | 344 | 0.105 | 0.009 | 68 / 44 | 3588.9 | 0 | 29 | 29 |
| smoke-hybrid | 344 | 0.118 | 0.011 | 72 / 48 | 3645.3 | 300 | 29 | 29 |
| representative-rule | 1744 | 0.550 | 0.042 | 196 / 172 | 4043.6 | 0 | 127 | 127 |
| representative-hybrid | 1744 | 0.552 | 0.041 | 204 / 180 | 4039.6 | 1656 | 127 | 127 |
| volume-rule | 20928 | 6.675 | 0.402 | 196 / 172 | 4059.7 | 0 | 127 | 1296 |
| volume-hybrid | 20928 | 6.680 | 0.413 | 204 / 180 | 4063.7 | 19872 | 127 | 1296 |
| endurance-rule | 19584 | 5.957 | 0.499 | 96 / 72 | 4047.6 | 0 | 49 | 1484 |
| endurance-hybrid | 19584 | 6.120 | 0.514 | 96 / 72 | 4055.7 | 17928 | 49 | 1484 |

WAL* is the largest observed block-end file size before close, not a continuous
peak. The initial main file was 24 KiB. Final and growth use the main file
after close. Commit counts include silent health transitions. Hybrid volume
spent 6.680 of 10.844 s inside commit and 0.413 s draining. The checkpoint
path is the main measured cost. The throughput did not justify reducing
durability. Day 01's 8,291/s excluded persistence and transport, used a
different workload and is not an equivalent comparison.

The following counts were identical in both modes. Distinct transitions
were reconstructed from unique acknowledged envelopes after durable enqueue,
including transitions emitting multiple kinds. Incident IDs count unique
opens. The database keeps latest checkpoints, not a permanent transition log.

| Stage | Opens / escalations / closes | Distinct transitions | Incident / severity / health / telemetry | Backpressure | Retries |
| --- | --- | --- | --- | --- | --- |
| smoke | 2 / 1 / 2 | 14 | 5 / 9 / 9 / 6 | 5 | 0 |
| representative | 8 / 2 / 8 | 59 | 18 / 51 / 29 / 29 | 28 | 0 |
| volume | 90 / 24 / 90 | 585 | 204 / 500 / 183 / 409 | 336 | 0 |
| endurance | 108 / 72 / 108 | 689 | 288 / 437 / 365 / 394 | 324 | 54 |

## O. Endurance and growth

Each endurance process covered 8,640 virtual seconds per room (2.4 hours)
in under 11 wall seconds. Each recorded 72 OFFLINE and 72 RECOVERING
transitions, 108 opens, 72 escalations and 108 closes. There were 1,538
send attempts, 54 transient failures, 54 retries and 1,484 unique ACKs per
mode. Every block ended with an empty live and dead outbox. Final active
count was zero. The final main file was 96 KiB in both modes.

First-to-last block RSS grew from 40.71 to 48.66 MB for rules and from
41.60 to 49.55 MB for hybrid. The mock intentionally retains every accepted
envelope and the harness retains timing samples. These figures include both.
They do not demonstrate leak-free operation or an upper bound on disk growth
under prolonged non-delivery. A sustained outage can fill the outbox. The
test does not establish 2.4 hours of continuous real-time operation.

## P. Illustrative demand at one observation every two seconds

| Rooms | Observations/s | Hybrid volume throughput divided by demand |
| ---: | ---: | ---: |
| 1 | 0.5 | 3851x |
| 15 | 7.5 | 257x |
| 50 | 25 | 77x |
| 100 | 50 | 39x |

These ratios use the measured 15-room accelerated hybrid workload. They
are arithmetic comparisons only. Fifty and 100 concurrent rooms were not
benchmarked. Contention, burstiness, physical ESP-NOW capacity, serial
bandwidth, packet loss, backend latency and different retention policies
require independent measurement before any deployment decision.

## Q. Regression and safety evidence

263 tests passed, including 54 new runtime cases and the 22 original
telemetry fixtures. Existing tests retained critical rule precedence under
low scores, invalid predictions and model failure. Warning, critical,
missing data, active outage, capacity and checkpoint tests all passed.
Both local demos used 450 inputs, 432 inferences, 28 mock acknowledgments,
zero inference failures and no pending or dead events. The original demo
recorded 434 checkpoint commits, one open, one escalation and one close.
The stopped health preview showed three STARTUP rooms and three last-committed
HEALTHY values. Neither incident recovery nor a safety classification was
manufactured from missing measurements.

## R. File inventory

* Modified README.md, docs/release.md, docs/member-2.md and
  src/detection_engine/{delivery,runtime,sources,lab}.py.
* Added tests/test_reliability.py, tools/runtime_bench.py, docs/runtime-recovery.md,
  docs/day2-runtime-results.json and this report.
* Local generated/d02c/verified holds eight final raw JSON results and two
  demo directories. The parent holds the initial pass and idle.json.
  Temporary benchmark and fault-injection stores were isolated from prior
  databases. The aggregated results SHA-256 is
  `5baabe9bcf117be1e8101e0de11ed1afb57563b834dfa1a999ab903db43f34e9`.

## S. Execution record

From detection-engine in PowerShell. The loop expresses the four stage pairs
run in order. Choose a fresh output folder on replay. The harness refuses
to replace a result. The initial pass used generated/d02c directly. After
strengthening clock and queue checks and instrument accounting, all stages
were rerun into verified. Only those final measurements appear above.

```powershell
$p = '.venv\Scripts\python.exe'
$m = 'generated/lab/fit/forest.model.json'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
$d = 'generated/d02c/verified'
& $p -m pip check
& $p -m pytest -q
& $p -m pytest -q tests/test_reliability.py --tb=no
& $p -m pytest -q tests/test_reliability.py tests/test_release.py --tb=short
foreach ($stage in 'smoke','representative','volume','endurance') {
    & $p tools/runtime_bench.py $stage rule $d
    & $p tools/runtime_bench.py $stage hybrid $d --model $m --sha256 $pin
}
& $p -m pytest -q tests/test_reliability.py --tb=short
& $p -m pip check
& $p -m pytest -q -k TEL-F
& $p -m pytest -q
& $p -m detection_engine demo --model $m --sha256 $pin --out "$d/demo"
& $p -m detection_engine health --db "$d/demo/state.sqlite"
& $p -m detection_engine demo --model $m --sha256 $pin --review-policy persistent --out "$d/persistent"
```

Initial baseline 209 passed. Before fixes 22/32 new probes failed. The
combined focused run passed 79 after the first fixes. Final reliability
suite 54 passed in 3.64 s. pip check found no broken requirements. TEL-F
22 passed in 0.41 s, 241 deselected. Final full run 263 passed in 8.77 s.
The snapshot, old database copy, lookup microbenchmark, idle probe and
result aggregation used local Python snippets via the same interpreter.

## T. Errors, corrections and remaining limits

The sandbox denied direct access to the Windows Store interpreter. Approved
execution used the same project environment. No security control was disabled.
An initial PowerShell file-list expression failed to parse and was replaced
with direct paths. All reproduced runtime regressions have passing checks.
The additional elapsed-time failure was discovered after the first benchmark
pass, so those timing files were retained separately.

Process interruption is not power-loss testing. An uncommitted observation
or volatile queue can be lost in a crash. Retain input for replay. Checkpoint
hashes are integrity checks, not authentication. They cannot detect every
row deletion or intentional rewrite. No unattended source supervisor,
dead-row reconciliation service, trusted device clock or external durable
receiver exists. The synchronous adapter can block ingestion and must bound
its own waits. The tested mock is not evidence of remote acceptance.

## U. Git status

Main HEAD unchanged at the revision in B. The staged diff is empty. Batch A/B
changes remain in the working tree with the additions in R. Git's Windows
line-ending conversion warnings are informational. No staging, history changes,
branch changes, pushes or unrelated workspace edits occurred. All work stayed
inside detection-engine.

## V. Next-batch recommendations

Keep the verified runtime and both hybrid configurations as references.
Agree with Member 2 on durable receiver idempotency, event ordering after
terminal rejection, replay identity, operator reconciliation and bounded
transport deadlines before any live integration. Define upstream retention
and reboot clock semantics. Test sustained backlog and wall-clock endurance
separately if authorized. No Batch D, hardware or backend work was started.
