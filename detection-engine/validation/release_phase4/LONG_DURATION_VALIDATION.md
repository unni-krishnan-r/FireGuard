# Accelerated operation and capacity

Times below describe simulated exposure. Long runs were split by subsystem to avoid treating a sparse checkpoint test, a full in-memory rule loop and a delivery model as equivalent.

## Continuous rule path

[Two workers](horizon.py) evaluated three independent rooms with seeds 401172–401174, nominal two-second samples, one synthetic hot burst per room-hour, invalid siblings, recovery, and a classified generation change every six simulated hours after startup. Each verified order is supplied. No crypto, cloud, SQLite or ML runs on this dense path.

| Elapsed | Evaluations | Critical samples | Generation changes | Opens / provisional / closes |
|---|---:|---:|---:|---:|
| 24 h | 129,600 | 216 | 9 | 72 each |
| 72 h | 388,800 | 648 | 33 | 216 each |
| 7 d | 907,200 | 1,512 | 81 | 504 each |
| 30 d | 3,888,000 | 6,480 | 357 | 2,160 each |

The [run](results/horizon.json) retained ID through every programmed burst and closed at the expected step. The workers used 500.79 CPU seconds across room tasks. Each room contributed 6,480 sampled timings. Per-room P50 was 0.105–0.123 ms, P95 0.269–0.275 ms, P99 0.493–0.562 ms. Peak worker working set was 41.08 MiB. Host scheduling produced maxima up to 29.51 ms. This is an accelerated deterministic stress pattern.

## Real SQLite on synthetic time

[Final measurement](results/checkpoint_profile.json) used the sealed v5 store. The three-hour hybrid profile follows the [earlier Phase 2 workload](../restart_phase2/results/final/scenarios.json) but no longer requires equal legacy and verified snapshots because recovery differs.

| Measurement | Earlier verified profile | Final verified profile |
|---|---:|---:|
| Observations and opens | 16,200 and 36 | 16,200 and 36 |
| Processing P50 / P95 / P99, ms | 0.747 / 1.098 / 3.522 | 1.123 / 2.211 / 5.539 |
| Pending plus deferred | 16,350 | 16,422 |
| Live main file / WAL bytes | 19,918,848 / 4,194,192 | 20,123,648 / 4,218,912 |
| Reopen, s | 0.486 | 0.500 |

Processing sums host observation and proof handling. It excludes network and synthetic reply construction. The full loop took 22.92 wall seconds, 18.61 CPU seconds and averaged 706.9 observations/s. All 144 hot samples were critical, 36 incidents closed, zero unresolved. Advisory signal processing P50/P95/P99 was 0.569/1.221/1.553 ms. Integrity returned OK and the closed file measured 20,135,936 bytes. More checkpoint work and recovery events are observable. Different system loads preclude attributing every timing change to code.

The sparse run used hourly boot changes, one intentionally unproved critical observation per room-hour, further normal samples, silence and daily owner recovery. Three incident IDs remained active. Every missing proof added one unresolved hold.

| Time | Unresolved | Pending / deferred | Final closed bytes |
|---|---:|---:|---:|
| 24 h | 72 | 12 / 783 | 1,253,376 |
| 72 h | 216 | 12 / 2,367 | 3,538,944 |
| 7 d | 504 | 12 / 5,535 | 8,110,080 |
| 30 d | 2,160 | 12 / 23,751 | 34,398,208 |

The earlier sparse run in [horizon](results/horizon.json) ended at 33,411,072 bytes before the additional evidence seals. The final recheck retained the same counts. Sparse file size cannot size full-rate retention. Full-rate three-hour growth alone would imply roughly 4.83 GB at a simple 240× multiple, before safety margin, extra failures and copies. This is a planning illustration, not a measured storage requirement.

## Projected cloud queue

![Peak demand](figures/demand.svg)

The [v2 simulation](QUOTA_AND_DELIVERY.md) has separate delivery assumptions. At protected N=30 and one hour offline per day, nominal outstanding records were 6 at day 7 and 9 at day 30. Under repeated disturbances the same policy yielded 356,964 and 1,528,143. At day 30, 11,334 of the queued records were incident envelopes. Attempt amplification was about 1.005 per event ACK. A successful short test cannot compensate for input above sustainable daily service. Keep sustained publishing blocked. The 16 MiB free-space alarm is a last warning. Require an earlier site-specific capacity stop and independent local fallback.
