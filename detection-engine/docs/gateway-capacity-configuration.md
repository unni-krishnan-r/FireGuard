# Gateway capacity configuration | D3-T07

16 December 2026. The Gateway now exposes the existing Config.outbox_limit.
No SQLite schema, transaction, detection policy, advisory policy or event
identity changed. The preset is an explicit choice.

## Controls

| Input | Meaning |
|---|---|
| Omit both flags | Existing 10,000 rows, telemetry_every=0. Transitions still queue. |
| --outbox-limit N | Integer 4 through 1,000,000 inclusive for capture or database-backed session replay. Includes pending and dead rows. |
| --telemetry-every N | Existing interval, 0 through 1,000,000. A positive N samples admitted sequence numbers divisible by N. |
| --demo-preset | Capture only, 75,000 slots and every admitted reading. Reject combinations with either explicit queue flag. |
| --duration S | Live elapsed seconds. Preset defaults to 10,800 and accepts a shorter positive duration. The existing live stop condition checks connected heartbeat boundaries. |

The preset expects at most three rooms including restored assignments. Extra
rooms discovered during streaming trigger a warning and a revised estimate.
This is capacity planning, not device authentication or admission control.
The finite record-demo command still uses its short synthetic script. The
preset does not extend that script or initiate a hardware session.

Illustrative offline command from detection-engine with fresh paths

~~~powershell
.\.venv\Scripts\python.exe -B -m detection_engine record-demo --demo-preset --record generated/demo-f-session --db generated/demo-f.sqlite
~~~

## Admission and monitoring

1. Config and Gateway argument validation run before acquisition. Runtime
   opens the checkpoint under its existing exclusive lock. Capacity checks
   run after restoration and before recording or serial reads. An early
   stop can leave an initialized database. Preserve it and choose fresh
   output names for a new mock run.
2. Subtract pending and dead counts from the configured limit. Reject a
   start with fewer than four free rows or less than the planned allowance.
   A duration plans rooms × ceil(seconds/2) input slots. Budget four envelopes
   per slot when telemetry export is enabled, three when off. This intentionally
   overestimates sparse telemetry. The three-room preset plans 64,800 new rows,
   leaving up to 10,200 existing rows in the nominal plan. Extra silent health
   transitions and device rates can invalidate this estimate. Without duration
   or preset there is no full-session forecast.
3. Estimate free space using shutil.disk_usage on each destination volume.
   Reserve 16 MiB of margin per volume including WAL headroom, 4 KiB per
   planned envelope and 8 KiB per scheduled input if recording. Combine
   budgets on the same device. These are conservative policy choices based
   on [Batch E](offline-capacity-verification.md), not space reservations.
   JSONL ticks, diagnostics, WAL and other processes can use additional space.
   Unknown or inadequate initial disk headroom stops capture. During capture
   missing or low disk margin is a warning, not automatic deletion or thinning.
4. The capacity_preflight and capacity log records include the pending/dead
   split, remaining rows, planned rows, disk margin, recent generation rate,
   estimated_offline_s and estimate_only. Once at least ten input seconds
   elapse, divide newly committed envelopes by the interval. Use the larger
   of that rate and nominal telemetry rate (rooms / (2 × N), zero when off).
   Divide remaining slots by that rate. A zero rate yields null. This duration
   is an outbox-only forecast, not a disk or connectivity guarantee.
5. Refresh on the input clock every ten seconds, at room growth and occupancy
   threshold changes. Warn at 80%, 95% or fewer than eight slots, and below
   four slots. Warn for dead rows, shortfall versus plan or observed pace,
   and disk margin. Warning changes are logged even with --monitor-seconds 0.
   Console and final reports refresh actual counts. Rate and warnings refer
   to the most recent capture sample. Only the mock drains after acquisition.
   The session records effective capacity and preset under software. Replay
   uses its own explicit options and a fresh database, without capture forecasts.

## Critical incident protection

The smallest approved protection is admission control and early warnings
using the existing atomic checkpoint. No row eviction, automatic telemetry
reduction, emergency bypass or unreviewed persistence change occurs.

| Option | Assessment |
|---|---|
| Existing recorder | The observation is written before Runtime.process. A failed capture lacks a complete seal. Preserve incomplete data for review. It is not an automatic or guaranteed replay source. |
| Reserved slots | Could defer saturation for critical changes. Withholding selected telemetry requires an explicit durable alternative or agreed policy. Any finite reserve can fill. |
| Configurable export | Choose sparse or disabled telemetry before a run under an approved policy. This reduces traffic without changing local detection, but loses full-rate cloud coverage. No automatic fallback. |
| Independent durable detection journal | Consider if detection must continue despite an exhausted delivery queue. Requires separate approval for atomicity, ordering, reconciliation and crash recovery. Same-device disk exhaustion remains possible. |

If an event group does not fit, the entire checkpoint transaction rolls back.
A CRITICAL decision may exist only in memory. Capture logs the uncommitted
input warning, exits and marks any recording incomplete. Physical disk
failure can also prevent writing that marker. Preserve the database and WAL,
restore space or use reviewed capacity settings, reopen with matching source
and time continuity, and explicitly recover the rejected input from retained
evidence. Never infer that a missing incident was safely processed.

## Acceptance evidence

The [tests](../tests/test_gateway_capacity.py) drive the real capture loop
with a finite injected serial object, three rooms and falling polarity as a
synthetic assumption. No physical port is touched. Each uninterrupted profile
uses 5,400 two-second slots per room and a final diagnostic boundary. The
mixed script includes missing values, elevated gas, critical transitions and
three active incidents at shutdown. The adverse script alternates available
and unavailable readings after 30 warmup slots. Unlike Batch E, these runs
have no midpoint restart. Counts therefore differ.

| Profile | Inputs | Envelopes | Mock ACKs after capture | Pending | Dead |
|---|---:|---:|---:|---:|---:|
| Mixed | 16,200 | 16,284 | 64 | 16,220 | 0 |
| Repeated sensor loss | 16,200 | 48,420 | 64 | 48,356 | 0 |

The existing mock makes one failed attempt and one bounded drain after
capture. Tests account for all unique IDs across receipts and pending rows,
check stored checksums and count every telemetry message. They verify
restart with pending and terminal rows and critical overflow separately.
Copies of three empty-outbox Day 2 checkpoints restored with unchanged
logical dumps and original hashes in 0.028 s. No cloud durability claimed.
