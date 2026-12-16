# Offline capacity and recovery verification

D3-T06 · 16 December 2026 · Synthetic, accelerated software verification only.

## Protocol and reproducibility

The [benchmark](../tools/offline_capacity.py) uses the existing decoder, Input,
Runtime, Config, SQLite Store and Batch C MockBackend. The only new workload
logic is deterministic frame generation, orchestration and measurement. No
Firebase SDK, recorder files, hardware ports, network calls or external
deliveries. It models an outage by **suspending all delivery calls** during
capture. Repeated network failures left running through an outage would consume
the current retry budget. Those are separate failure semantics.

Run each line from the repository root in a separate PowerShell invocation.

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_offline_capacity.py tests/test_day3_contract.py
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -B tools/offline_capacity.py generated/d03e-02
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

For a new run choose an unused output folder in generated. Existing output
folders are rejected. Use the existing offline Python environment without
optimization. Assertions are mandatory. The final command repeats the whole
suite. JSON records in [the local results directory](../generated/d03e-02/)
include phase timings, counts, active incident IDs, digest, disk sizes,
memory and recovery results. Generated output is intentionally ignored by
Git. Each database is private to its case and temporary. No owner databases
were opened. No production defaults were changed.

### Workloads

- Each room supplies 5,400 scheduled DATA lines, at logical seconds 0, 2,
  ..., 10,798. Rooms are visited in increasing order at each tick. Full export
  is enabled with telemetry_every=1. Use default rule mode and simulated
  falling polarity. No ML, hardware calibration or physical behavior inferred.
- Normal uses small deterministic variations in temperature, humidity and
  both ADC values. Mixed starts from normal and includes 11 missing-sensor
  frames per room (zero-based ticks 120–124 and 4000–4005). Missing frames
  remain valid structured observations with unavailable values. Elevated
  gas at 600–604 precedes critical rail values at 605–609. Critical values
  also cover 2695–2704 across restart and tick 5399 at shutdown.
- Churn is an adversarial three-room stress profile. After 30 warmup ticks
  per half, every odd tick contains four unavailable measurements. A reading
  still arrives every two seconds. Health and severity can both change with
  each sample. This is not an estimate of real sensor reliability. Separate
  tests cover complete silence, STALE and OFFLINE.
- Each surviving case closes with pending events at minute 90. A separate
  Python process restores the same SQLite checkpoint and continues the input
  schedule. Closing the capture process at the end or on capacity failure is
  followed by a fresh verification process. The restart validates persisted
  state. Feature windows, baselines and recovery streaks are cold on restart.
  No claim of uninterrupted real-time sampling during a process restart.
- Every 75,000-row three-room mixed and churn run additionally reconnects
  after capture. Inject one retryable failure, check that delivery at +0.5 s
  is deferred, then drain with a budget of 64 per call from +1 s. Compare
  every receipt in order and reopen again. This uses synthetic scheduling,
  not an actual delay or network throughput measurement.

### Measurement basis

Two cases may run concurrently, each with sequential fresh Python processes.
Wall time per case includes process creation, reopen, integrity scans and any
drain, through verification. Do not sum overlapping wall times. Processing
seconds include frame generation, decoding, detection, checkpoint commits
and periodic file measurements, excluding startup, separate audit passes and
drain. Throughput is committed readings divided by these processing seconds.
Peak memory is the larger Windows process peak working set reported by
psutil across acquisition phases, including each phase's audit. It excludes
the scheduler and the later receiver process. WAL is sampled every 100
successful inputs and at phase boundaries, so the reported maximum is a
sampled maximum. Main growth uses the final post-close size minus the newly
opened database size. WAL files are recycled and checkpointed on close.
Neither metric is total physical disk I/O. MiB denotes 1,048,576 bytes.

### Integrity checks

Before and after each restart, verify key equality with the JSON body, canonical
encoding and every stored SHA-256 checksum. In rowid order hash the concatenated
canonical arrays [id, body, checksum]. Compare this digest, type and action
counts, pending/dead totals, active IDs and severities across processes.
For overflow use the last committed room rows rather than speculative memory.
The count increase must equal committed envelopes and the telemetry increase
must equal committed readings. Successful runs of the same profile and room
count must agree across all passing limits. Drained receipts must reproduce
the entire ordered digest and unique count. This checks accidental mutation
or loss within the test. It does not authenticate sources.

## Results for all 28 trials

Windows, Python 3.13.14, SQLite 3.50.4, psutil 7.2.2. Final benchmark exit
0 in 133.58 wall seconds. Each full case models three hours. Results are
single measurements on this machine under two-case concurrency. Successful
throughput is not a latency guarantee. The first 17-case exploratory run
saved its results then failed while printing the psutil version due to an
attribute typo. The corrected script ran the expanded matrix in d03e-02.
Only that rerun is tabulated.

### Input and event accounting

Readings shows generated/committed. Events shows generated/committed pending.
Generation includes the attempted transaction that rolled back. The generator
stops at the first overflow, so unattempted scheduled inputs are excluded.
Every case had **zero dead rows before reconnect**. Time is the first failed
input (hour:minute:second) or completion. Kinds show committed telemetry,
severity, health and incident in that order. Active counts at shutdown are
taken from committed state.

| Profile | Rooms | Limit | Readings | Events | Kinds T/S/H/I | Active | Outcome |
|---|---:|---:|---:|---:|---|---:|---|
| normal | 1 | 10000 | 5400/5400 | 5404/5404 | 5400/2/2/0 | 0 | Complete |
| normal | 1 | 25000 | 5400/5400 | 5404/5404 | 5400/2/2/0 | 0 | Complete |
| normal | 1 | 50000 | 5400/5400 | 5404/5404 | 5400/2/2/0 | 0 | Complete |
| normal | 1 | 75000 | 5400/5400 | 5404/5404 | 5400/2/2/0 | 0 | Complete |
| normal | 2 | 10000 | 9993/9992 | 10001/10000 | 9992/4/4/0 | 0 | Stop 02:46:32 |
| normal | 2 | 25000 | 10800/10800 | 10808/10808 | 10800/4/4/0 | 0 | Complete |
| normal | 2 | 50000 | 10800/10800 | 10808/10808 | 10800/4/4/0 | 0 | Complete |
| normal | 2 | 75000 | 10800/10800 | 10808/10808 | 10800/4/4/0 | 0 | Complete |
| normal | 3 | 10000 | 9989/9988 | 10001/10000 | 9988/6/6/0 | 0 | Stop 01:50:58 |
| normal | 3 | 25000 | 16200/16200 | 16212/16212 | 16200/6/6/0 | 0 | Complete |
| normal | 3 | 50000 | 16200/16200 | 16212/16212 | 16200/6/6/0 | 0 | Complete |
| normal | 3 | 75000 | 16200/16200 | 16212/16212 | 16200/6/6/0 | 0 | Complete |
| mixed | 1 | 10000 | 5400/5400 | 5431/5431 | 5400/13/12/6 | 1 | Complete |
| mixed | 1 | 25000 | 5400/5400 | 5431/5431 | 5400/13/12/6 | 1 | Complete |
| mixed | 1 | 50000 | 5400/5400 | 5431/5431 | 5400/13/12/6 | 1 | Complete |
| mixed | 1 | 75000 | 5400/5400 | 5431/5431 | 5400/13/12/6 | 1 | Complete |
| mixed | 2 | 10000 | 9945/9944 | 10001/10000 | 9944/24/22/10 | 0 | Stop 02:45:44 |
| mixed | 2 | 25000 | 10800/10800 | 10862/10862 | 10800/26/24/12 | 2 | Complete |
| mixed | 2 | 50000 | 10800/10800 | 10862/10862 | 10800/26/24/12 | 2 | Complete |
| mixed | 2 | 75000 | 10800/10800 | 10862/10862 | 10800/26/24/12 | 2 | Complete |
| mixed | 3 | 10000 | 9929/9928 | 10001/10000 | 9928/30/27/15 | 0 | Stop 01:50:18 |
| mixed | 3 | 25000 | 16200/16200 | 16293/16293 | 16200/39/36/18 | 3 | Complete |
| mixed | 3 | 50000 | 16200/16200 | 16293/16293 | 16200/39/36/18 | 3 | Complete |
| mixed | 3 | 75000 | 16200/16200 | 16293/16293 | 16200/39/36/18 | 3 | Complete |
| churn | 3 | 10000 | 3394/3393 | 10002/9999 | 3393/3303/3303/0 | 0 | Stop 00:37:42 |
| churn | 3 | 25000 | 8454/8453 | 25002/24999 | 8453/8273/8273/0 | 0 | Stop 01:33:54 |
| churn | 3 | 50000 | 16200/16200 | 48240/48240 | 16200/16020/16020/0 | 0 | Complete |
| churn | 3 | 75000 | 16200/16200 | 48240/48240 | 16200/16020/16020/0 | 0 | Complete |

All 22 completed cases met their full input schedule. Six expected capacity
stops preserved the committed prefix but failed the continuous-detection goal.
No pending or dead rows were silently evicted. Stopping with a rejected input
is not lossless acquisition. The original input must remain replayable.

### Disk, working set and throughput

Each initial database was 24,576 bytes. Main growth, sampled WAL and
acquisition process peak are in MiB. Phase times are summed per case.
Wall includes drain where performed. Rate counts only committed observations.

| Profile | Rooms | Limit | Main growth | WAL | Peak RAM | Processing s | Readings/s | Wall s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| normal | 1 | 10000 | 4.70 | 3.96 | 33.99 | 2.933 | 1841 | 3.97 |
| normal | 1 | 25000 | 4.70 | 3.96 | 33.95 | 3.090 | 1748 | 4.15 |
| normal | 1 | 50000 | 4.70 | 3.96 | 33.93 | 3.096 | 1744 | 4.10 |
| normal | 1 | 75000 | 4.70 | 3.96 | 33.89 | 3.011 | 1794 | 4.01 |
| normal | 2 | 10000 | 8.70 | 3.96 | 33.96 | 5.653 | 1768 | 7.19 |
| normal | 2 | 25000 | 9.42 | 3.96 | 33.89 | 6.807 | 1587 | 8.24 |
| normal | 2 | 50000 | 9.42 | 3.96 | 33.97 | 6.540 | 1651 | 7.98 |
| normal | 2 | 75000 | 9.42 | 3.96 | 33.90 | 6.176 | 1749 | 7.61 |
| normal | 3 | 10000 | 8.70 | 3.96 | 33.96 | 5.678 | 1759 | 7.26 |
| normal | 3 | 25000 | 14.11 | 3.96 | 34.02 | 9.386 | 1726 | 11.23 |
| normal | 3 | 50000 | 14.11 | 3.96 | 33.98 | 9.340 | 1735 | 11.20 |
| normal | 3 | 75000 | 14.11 | 3.96 | 33.96 | 9.749 | 1662 | 11.54 |
| mixed | 1 | 10000 | 4.75 | 3.95 | 34.07 | 3.062 | 1764 | 4.13 |
| mixed | 1 | 25000 | 4.75 | 3.95 | 34.14 | 3.056 | 1767 | 4.14 |
| mixed | 1 | 50000 | 4.75 | 3.95 | 34.06 | 3.050 | 1770 | 4.13 |
| mixed | 1 | 75000 | 4.75 | 3.95 | 33.89 | 3.021 | 1788 | 4.09 |
| mixed | 2 | 10000 | 8.75 | 3.96 | 33.95 | 5.834 | 1704 | 7.24 |
| mixed | 2 | 25000 | 9.50 | 3.96 | 34.11 | 6.335 | 1705 | 7.81 |
| mixed | 2 | 50000 | 9.50 | 3.96 | 33.98 | 6.125 | 1763 | 7.56 |
| mixed | 2 | 75000 | 9.50 | 3.96 | 33.95 | 6.020 | 1794 | 7.50 |
| mixed | 3 | 10000 | 8.74 | 3.98 | 34.09 | 5.523 | 1798 | 7.04 |
| mixed | 3 | 25000 | 14.22 | 3.98 | 33.93 | 9.379 | 1727 | 11.17 |
| mixed | 3 | 50000 | 14.22 | 3.98 | 33.95 | 9.355 | 1732 | 11.15 |
| mixed | 3 | 75000 | 14.22 | 3.98 | 34.12 | 9.158 | 1769 | 17.57 |
| churn | 3 | 10000 | 10.66 | 3.98 | 34.26 | 2.189 | 1550 | 3.19 |
| churn | 3 | 25000 | 26.61 | 3.98 | 34.21 | 5.912 | 1430 | 9.40 |
| churn | 3 | 50000 | 51.50 | 3.98 | 34.26 | 12.286 | 1319 | 17.11 |
| churn | 3 | 75000 | 51.50 | 3.98 | 34.17 | 12.261 | 1321 | 33.86 |

Acquisition working set ranged from 33.89 to 34.26 MiB. The heaviest observed
database grew 51.50 MiB and the largest observed WAL was 3.98 MiB. These
figures exclude recording files, reserved disk space, unrelated processes and
retained old runs. Raising the row limit does not preallocate that many rows.

### Integrity and lifecycle evidence

All 28 committed prefixes reopened and matched the recorded audit. Twenty-seven
cases reached the 90-minute restart. The 10,000-row churn case stopped earlier.
The 75,000-row three-room mixed trial recovered 8,154 pending events and
three active CRITICAL IDs at the midpoint. Restore took 0.145 s.
Each full mixed trial produced three opens, one escalation and two closes
per room. At the final tick a new incident was active in every room. An
active ID at the midpoint was preserved on reopen; the distinct final
opening was intentional. There was no active incident in normal or churn.

Successful cross-capacity digests of ordered (key, body, checksum) triples

| Profile | Rooms | SHA-256 |
|---|---:|---|
| normal | 1 | `1d085e18e6ee479d75a07f99b9b4941367b2ee3efd43ecbd797277c85e255487` |
| normal | 2 | `6d5126c3c4863c1e774c9176ba0f9177542eadbaad4b3584a7be2ef9098ac672` |
| normal | 3 | `3b399208f2953204b5b15ec2381b3461afc442e3f632f84908557c08efcdc578` |
| mixed | 1 | `2b03584af9a9b394cfbe16b0a25f3c27c31c79987b392a19355b518b12d1e181` |
| mixed | 2 | `38ad24febb6a434c2b3ac8d61682db158559e8fb9d0e278e281350f574fc14bd` |
| mixed | 3 | `61b0aedaabac7e991ed3a250f989f48065b38df4495e2790e672b170d5230ce3` |
| churn | 3 | `a114f5610baa376e173f2cd7e2ed3bfcb4721d2441db230dd902a30188732dc1` |

### Controlled mock reconnection

| Three rooms, 75k | Final reopen s | ACKs | Batches | Drain s | ACK/s | Receiver process peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| mixed | 0.304 | 16293 | 255 | 6.356 | 2563 | 97.63 |
| churn | 0.855 | 48240 | 754 | 16.666 | 2895 | 235.18 |

Both drains ended with zero pending and zero dead, retained the expected
incident state after reopening, and reproduced the full ordered digest.
The in-memory mock stores every received object, explaining much higher
drain-process memory. Its deduplication disappears when it is destroyed.
No Firestore latency, remote restart or network durability was measured.
Do not use the mock rate to forecast cloud catch-up. The churn volume also
exceeds the [modeled Spark daily write budget](cloud-cost-analysis.md).
Retain the backlog, check actual remaining quota and pace across quota
windows. Never mark undelivered events accepted.

## Boundary tests and root cause

[Store.commit](../src/detection_engine/delivery.py) updates room state and
inserts the whole envelope group in one transaction. It counts pending and
dead rows together after insertion. If the limit is exceeded it raises
OverflowError and SQLite rolls back the group and checkpoint. A 9,999-row
outbox with one free slot therefore rejects a three-row group. No priority
reservation exists. Advisory data is embedded in the four kinds and
does not consume a separate row.

[Runtime](../src/detection_engine/runtime.py) has already evaluated the
sample and mutated memory when commit fails. It marks outbox_capacity and
rejects subsequent processing. No result returns to the caller for that
sample. In [Gateway capture](../src/detection_engine/gateway.py) the read
loop unwinds before recording a processed result or console observation.
An interrupted recording is not a sealed replay source. No hardware reader
was exercised. Previously committed rows survive for delivery after reopening.
A direct Store drain does not repair the failed Runtime. Reopen under the
same settings and replay from the first uncommitted input. Do not trust
speculative state or assume automatic serial retransmission.

[Six boundary cases](../tests/test_offline_capacity.py) prove that four
telemetry-only rows with 0, 1, 2 or 3 free slots prevent a four-envelope
critical input from committing. They verify the in-memory CRITICAL decision,
rollback to the prior head with no new durable incident, refusal of later
samples, then explicit replay after draining and durable critical restoration.
A fifth case retains a terminal dead row while reopening with one additional
slot. The sixth demonstrates stale and offline health-only rows on silence
while a critical incident stays active. The existing [C01 tests](../tests/test_day3_contract.py)
cover identical retries, mutation conflicts, wrong ACKs, missing replies
and failed transport in addition to these capacity checks.

## Recommendation

- Keep 10,000 as the unchanged default. 25,000 is the smallest tested limit
  completing normal and mixed sessions in all three room counts. It failed
  repeated missing-sensor changes at 01:33:54.
- **50,000 is the smallest candidate passing every tested profile.** At
  48,240 rows just 1,760 slots remain. Choose **75,000 for the proposed
  dedicated three-room full-sync demo preset**. It passed the same cases
  and leaves 26,760 slots in the heaviest run. At most four envelopes per
  scheduled reading gives a conservative 64,800 sample-related rows. This
  is an upper allowance, not an observed simultaneous combination. The
  additional 10,200 slots must cover any extra silent transitions, prior
  dead or pending work and margin. Different rates or sources change this
  estimate. No finite row limit guarantees arbitrary disconnected operation.
- The smallest code change for later approval is to expose and forward the
  existing validated Config.outbox_limit through Gateway configuration.
  Select telemetry_every=1 and the preset explicitly. Require a clean or
  reconciled starting inventory and free disk preflight including recording,
  WAL and room for recovery. Never clear a database to make space. Enforce
  the approved three-room assignment because the current monitor can learn
  additional rooms. Display occupancy, dead count, oldest age and estimated
  time remaining. Reconcile before the limit. Do not silently thin telemetry
  or discard events. There is no production change in this batch.

## Future slow-request isolation, proposal only

The single SQLite owner currently calls Adapter.send synchronously in
Store.deliver. A slow SDK call there would block acquisition. Make the
smallest future split between selecting one due row and applying its ACK.
Keep transactions and all database access on the owner thread. Use one
standard-library worker and one bounded in-flight slot (for example a single
Future guarded by a nonblocking capacity check). The worker receives immutable
bytes and key only. SQLite remains the queue. Do not share the connection,
perform a second open or copy the entire backlog into memory.

The owner polls completion between samples without waiting. Validate the
pending key, checksum and dispatch generation before using existing typed ACK
semantics. A matching committed result or byte-identical durable receipt permits
deletion. Wrong keys and uncertain results preserve the row. Terminal conflicts
remain dead for review. Use the official Python SDK's finite RPC timeout and
bounded retry deadline. Coordinate SDK and local backoff, pause dispatch on
known connectivity or quota loss, and resume with backoff and jitter. Avoid
exhausting the three default retries during a prolonged outage. Preserve
head ordering and explicitly reconcile blocked predecessors.

On shutdown stop new dispatch, finish local commits, wait only for a bounded
in-flight result and retain unresolved work for exact retry after restart.
A Future timeout cannot stop an already running thread. Require a tested
SDK deadline, since interpreter shutdown may otherwise wait for the worker.
Reject stale completions after restart. Verify a sustained rate above 1.5
readings/s plus actual event fan-out before allowing concurrent sync. If one
worker cannot keep up, retain local capture and use a controlled post-session
drain before considering more concurrency. No adapter was implemented.
