# FireGuard demonstration usage and cost model

16 December 2026 · Academic use, on demand, 1–3 rooms. No continuous service
or 5–100 room deployment is assumed. Estimates below are arithmetic scenarios,
not observed invoices, live throughput tests or quota guarantees.

## First choice | Send every admitted two-second reading

**One 180-minute, three-room demonstration fits Firestore Spark under the
assumptions below.** With one dashboard, plan for 16,226 writes and 16,253
reads. The session consumes 81.13% of the daily free writes. Keep the full
local detection rate in every mode. No payment account is required for the
proposed Spark features. Expected incremental service charge within quota
is zero. On Spark expect interruptions if limits are reached.

[Firestore Standard pricing and listener rules](https://firebase.google.com/docs/firestore/pricing)
give 20,000 writes, 50,000 reads and 20,000 deletes per day, 1 GiB retained
and 10 GiB outbound per month for one eligible database per project.
Treat the whole run as occurring within one Pacific quota day. Check existing
usage, unsent backlogs and other clients first. Do not depend on a midnight
reset during an Indian presentation.

### Assumptions and reproducible arithmetic

- R rooms, M minutes, 30 readings/minute/room, no loss, counted over a
  half-open interval. N = 30 × R × M. Peak average is 1.5 samples/s at three
  rooms. The sender creates a single immutable receipt per sample. There is
  no additional latest-state write, per-sample heartbeat or receipt mirror.
- For comparison allow one hypothetical incident cycle per room with three
  actions, three severity and two health records. Add two immutable session
  markers. E = 8R + 2 extra writes. This is an illustration, not a bound or
  prediction. Replace it with actual fan-out. A preconfigured registry requires
  no edits during the run. W = N + E. Spare = 20,000 − W before other use.
- A single connected viewer watches bounded samples and transitions per
  room plus session markers, and reads the registry once. Allow one billable
  read per emitted document, one initial empty-query charge for each of
  2R + 1 listeners, and one registry read. D = W + 2R + 2. Producer allowance
  U = 1 registry read + two receipt lookups per incident action = 1 + 6R.
  Total modeled reads = U + viewers × D. This assumes no historical hydration,
  extra index-entry fees, dependent Rules reads, reconnects or SDK retries.
- Approximate retained size in MiB = (2N + 4E) / 1024. Viewer payload MiB =
  (1.25N + 3E + 2) / 1024. Sizes in KiB allow for metadata and some index
  overhead in storage. The repository's [four examples](proposal-examples.json)
  measured roughly 717 B for compact telemetry and 863–2,239 B for transitions
  using PowerShell JSON reserialization. These are **planning sizes**.
  Actual Firestore field paths, indexes, serialization, receipt wrapper,
  network overhead, acknowledgements and provider egress can differ.
  Do not store a second full copy of the payload in each document.

### Full synchronization matrix

| Rooms | Min | Samples | Writes | Spare writes | Viewer reads | Total reads, 1 viewer | Stored MiB | Viewer MiB |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 15 | 450 | 460 | 19540 | 464 | 471 | 0.92 | 0.58 |
| 1 | 30 | 900 | 910 | 19090 | 914 | 921 | 1.80 | 1.13 |
| 1 | 60 | 1800 | 1810 | 18190 | 1814 | 1821 | 3.55 | 2.23 |
| 1 | 120 | 3600 | 3610 | 16390 | 3614 | 3621 | 7.07 | 4.43 |
| 1 | 180 | 5400 | 5410 | 14590 | 5414 | 5421 | 10.59 | 6.62 |
| 2 | 15 | 900 | 918 | 19082 | 924 | 937 | 1.83 | 1.15 |
| 2 | 30 | 1800 | 1818 | 18182 | 1824 | 1837 | 3.59 | 2.25 |
| 2 | 60 | 3600 | 3618 | 16382 | 3624 | 3637 | 7.10 | 4.45 |
| 2 | 120 | 7200 | 7218 | 12782 | 7224 | 7237 | 14.13 | 8.84 |
| 2 | 180 | 10800 | 10818 | 9182 | 10824 | 10837 | 21.16 | 13.24 |
| 3 | 15 | 1350 | 1376 | 18624 | 1384 | 1403 | 2.74 | 1.73 |
| 3 | 30 | 2700 | 2726 | 17274 | 2734 | 2753 | 5.38 | 3.37 |
| 3 | 60 | 5400 | 5426 | 14574 | 5434 | 5453 | 10.65 | 6.67 |
| 3 | 120 | 10800 | 10826 | 9174 | 10834 | 10853 | 21.20 | 13.26 |
| 3 | 180 | 16200 | 16226 | 3774 | 16234 | 16253 | 31.74 | 19.85 |

### Practical limits and headroom

- Three rooms for 180 minutes leave 3,774 writes before other use. Reserve
  10% of daily writes as a planning margin. With that margin, prior writes
  plus backlog must be at most 1,774. Another three-room 15-minute rehearsal
  costs 1,376 writes and fits. A 30-minute rehearsal costs 2,726 and fits
  the absolute quota but exceeds that margin. Two maximum runs need 32,452
  writes. A second write per sample for a current-state document alone would
  bring a single maximum run to 32,426. SDK batching does not remove writes.
- One, two and three dashboards at maximum load estimate 16,253, 32,487 and
  48,721 reads respectively. Four would reach 64,955. Prefer one shared
  projected screen. Unsubscribe hidden tabs. Reconnecting with web persistence
  disabled can bill a new query. With persistence enabled this applies after
  more than 30 minutes disconnected. At a window of 30 per stream and two
  markers, a full three-room reload can add up to 182 documents plus registry
  and any history queries. Budget additional changes, removals, empty queries,
  rule lookups, retries, exports and console activity. One additional charge
  per telemetry update would add 16,200 reads per viewer.
- At 31.74 MiB per maximum run, 32 retained sessions approach 1 GiB. Thirty
  would use about 952 MiB before unmodeled overhead. Retaining ten would
  use about 317 MiB. Ten viewers' worth of separate maximum-run downloads
  total about 199 MiB before protocol overhead. Check actual sizes after
  the first rehearsal. Exempt unqueried body fields from indexing.
- Keep local sealed exports. Deleting one full run can require 16,226
  document deletes plus any related records. Listing or exporting those
  documents can also add reads. Schedule cleanup separately, after receipt
  reconciliation and approval. Deleting receipts too early defeats deduplication.
  Do not rely on TTL or managed backup/export on Spark.

## Optional synchronization policies

Use only when repeated sessions, weak connectivity or prior quota consumption
justify a change. These are design alternatives. None changes the local
two-second sampling or discards already queued envelopes.

| Policy | Uploaded telemetry records T | Trade-off |
|---|---|---|
| Full | 30RM | Preserves every admitted reading online |
| 15-second summary | 4RM | One time-window summary with count, quality, min/max and latest. Requires actual aggregation. |
| Incident-driven | 0 | Keep only E markers and transitions in this example. No continuous cloud telemetry or proof of freshness. |
| Hybrid | 4RM + 260R | One 10-minute full-rate window per room replaces 40 summaries with 300 samples. Other minutes use summaries. |

All rows include the same E overhead. Substitute T for N in the formulas
above for viewer reads, total operations and indicative storage. Summary
record size needs measurement. Each extra full-rate minute replacing summaries
adds 26 writes per room. The existing telemetry_every switch samples by
sequence and cannot produce a true time-window summary.

| Rooms | Min | Full writes | Summary writes | Event-only writes | Hybrid writes |
|---:|---:|---:|---:|---:|---:|
| 1 | 15 | 460 | 70 | 10 | 330 |
| 1 | 30 | 910 | 130 | 10 | 390 |
| 1 | 60 | 1810 | 250 | 10 | 510 |
| 1 | 120 | 3610 | 490 | 10 | 750 |
| 1 | 180 | 5410 | 730 | 10 | 990 |
| 2 | 15 | 918 | 138 | 18 | 658 |
| 2 | 30 | 1818 | 258 | 18 | 778 |
| 2 | 60 | 3618 | 498 | 18 | 1018 |
| 2 | 120 | 7218 | 978 | 18 | 1498 |
| 2 | 180 | 10818 | 1458 | 18 | 1978 |
| 3 | 15 | 1376 | 206 | 26 | 986 |
| 3 | 30 | 2726 | 386 | 26 | 1166 |
| 3 | 60 | 5426 | 746 | 26 | 1526 |
| 3 | 120 | 10826 | 1466 | 26 | 2246 |
| 3 | 180 | 16226 | 2186 | 26 | 2966 |

For three rooms and 180 minutes the respective one-viewer total read
estimates are 16,253, 2,213, 53 and 2,993. Retained storage is approximately
31.74, 4.32, 0.10 and 5.84 MiB. During a quiet event-only session E would
also decrease. No reduction is recommended by default.

## Comparison at maximum demonstration size

- [Realtime Database Spark](https://firebase.google.com/pricing) permits
  100 simultaneous connections, 1 GB stored and 10 GB/month downloaded.
  One writer and one viewer have ample connection headroom. The same 16,226
  logical records are roughly 20 MiB of content per viewer before [traffic
  overhead](https://firebase.google.com/docs/database/usage/billing). Tree
  layout, transaction reads, TLS and reconnects can multiply that. Subscribe
  only to bounded child changes. This is the stronger alternative for
  repeated full-rate sessions when Firestore daily writes are insufficient.
- [Supabase Free](https://supabase.com/pricing) lists 500 MB database space,
  5 GB egress, two million monthly Realtime messages and 200 peak connections.
  Estimate 16,226 inserts and roughly that many delivered changes per subscribed
  viewer if each insert yields one message. Measure actual message accounting,
  Postgres indexes and egress. A week of inactivity can pause a project.
- Local SQLite has no managed-service operation charge. At three rooms a
  disconnected default 10,000-row outbox fills after about 111 minutes
  before extra events. Two rooms can also exceed it at 180 minutes.
  See [capacity gates](firebase-integration-proposal.md#offline-capacity-and-recovery).
- Hosting is separate. An illustrative 2 MB static bundle loaded ten times
  without caching transfers 20 MB. Check both the [360 MB/day price table](https://firebase.google.com/pricing)
  and [10 GB/month usage guide](https://firebase.google.com/docs/hosting/usage-quotas-pricing).
  No file storage bucket, paid messaging, Functions or paid plan is budgeted.

## Preflight

Check remaining reads, writes, deletes, retained bytes, egress, intended
viewers and recovery backlog. Count rehearsal traffic on the same quota day.
If capacity is insufficient, choose a shorter demonstration, a user-selected
summary mode after implementation, or local-only capture. Pause cloud upload
on quota exhaustion and preserve the backlog. Do not silently discard
telemetry, switch billing plans or promise a live feed while disconnected.
