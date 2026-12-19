# FireGuard | Advanced computational validation

17 December 2026 · Independent D04 assessment · Academic prototype · Synthetic evidence only

**Decision. Resolve the early-reboot ambiguity before relying on incident continuity.** A simulated 20-second critical-temperature excursion disappeared completely for 56 consecutive pre-restart sequence positions. The durable store faithfully preserved the sequence history involved in the failure. By contrast, loss of the mock cloud service did not change the local decisions in a controlled three-room comparison.

The study started from a clean `main` at `ad3e38d1271edcb1948c21ce05b73db69f27c48d`. It exercised the existing implementation without changing thresholds, weights, firmware, production configuration, databases or reviewed evidence. No live Firebase access, credentials, billing, hardware, deployment, commit or push. This session did not start D04-B or D04-C.

[Reproduction guide, generator and assumptions](../validation/d04/README.md) · [Machine-readable results](../validation/d04/results/) · [Prior D04-A baseline](day4-batch-a.md)

## Ranked findings and decisions

Ranking reflects consequence, exposure in the intended demonstration and evidence strength. These priorities are engineering judgments, not estimated probabilities.

| Priority | Finding and evidence | Recommended action and acceptance test |
|---|---|---|
| 1 · Critical | **Node reset can suppress critical inputs.** A recent sequence 1 is a duplicate before the restart test runs. An older delayed 1 can instead reset history. Observed in [restart](../validation/d04/results/restart.json) and [replay](../validation/d04/results/faults.json) tests. | Review explicit boot identity and trustworthy acquisition timing across firmware, Gateway, checkpoint and replay. Until then treat ambiguous restarts as loss of coverage. Require a full phase sweep, replay controls, rollover and retained active incident IDs. Do not simply accept duplicates. |
| 2 · High | **Reopening changes evidence.** After 30 nominal readings, five readings at 33 °C and 570 gas ADC yielded WARNING continuously but UNKNOWN on a reopened v2 checkpoint. Reopening with changed runtime mode and review policy also succeeded. | Show a distinct relearning state. Review whether to persist validated feature history or require an explicit cold-start procedure. Record effective model, mode and policy with session provenance. Test weak onsets across restart boundaries. |
| 3 · High | **A held peak can outlast the stimulus.** Unknown optical polarity prevented closure for all 100 clean samples after an initial critical reading. A falling-profile control cleared after 8 s. Hot-offset and noisy runs accounted for all 241 open incidents at the end. | Preserve conservative holds. Explain which channel or baseline condition blocks recovery. Require documented polarity, stable calibration evidence and operator procedures before interpreting an uncleared peak as ongoing exposure. |
| 4 · High | **Partial evidence changes sensitivity.** Missing DHT and optical channels left 26/240 matched reviews. Invalid humidity left 76/240. Complete loss yielded 0/240. | Distinguish unavailable coverage, WATCH and confirmed review in displays and test scripts. Validate fault combinations independently. A threshold change is unsupported by this study. |
| 5 · High | **Authority remains broader than the application path.** The reporter can update event data within its effective IAM scope. The laptop can impersonate both principals. Firmware address matching and CSV source labels cannot establish cryptographic origin. These are design boundaries, not observed breaches. | Maintain separate keyless principals, review workstation trust and audit access. Require explicit risk acceptance or a reviewed enforcement boundary before activation. Review authenticated device provenance separately. |
| 6 · High | **Background progress depends on owner polling and disk.** With three quick polls each second the configured 3/s worker started about 1/s. Three-room telemetry alone offers 1.5/s. Deferred v2 rows continue consuming space. | Require a sustained owner-poll benchmark with real scheduling before CLI integration. Expose effective ACK rate, oldest backlog age and disk headroom. Exercise congestion with continued arrivals and a disk reserve. |
| 7 · High | **Dropouts can exhaust the local allowance.** Five of ten modeled profiles exceeded 18,000 attempts before retries. The ledger protected the small-cap fault test. | Budget for transitions as well as samples, reconcile prior usage, preserve the shared ledger and stop dispatch at the guard. Use shorter rehearsals if needed. |
| 8 · Medium | **Advisory sensitivity increases review burden.** Hybrid gained 20 new matches, lost one new edge and flagged 412 additional negative streams. | Keep the model advisory. Compare review burden by family on fresh, independently labeled data before considering policy changes. |
| 9 · Medium | **Freshness is clock-dependent.** The same report tested Expired at +35.001 s and Current when the clock moved back to +25 s. Advancing old source times can read Receiving during backlog replay. | Add a monotonic elapsed-time check and test backward clock adjustments, suspended tabs and backfill. Keep source age separate from listener activity. |
| 10 · Medium | **Reproducibility and user experience.** Python lock entries are version-only. Two web chunks exceed 500 kB. Timing has a long SQLite tail. | Review artifact hashes and dependency advisories separately. Repeat browser and storage profiling on target machines before setting latency requirements. |

### Why the reset case matters

[Room1](../../firmware/Room1/Room1.ino#L116) increments a fresh counter from zero. The [wire structure](../../firmware/libraries/FireGuardCommon/src/FireGuardCommon.h) includes device milliseconds, but Gateway CSV omits them and has no boot ID. [Tracker](../src/detection_engine/continuity.py#L34) consults recent history before checking for a possible restart. Its 64-step window includes the current head. [Monitor](../src/detection_engine/monitor.py#L201) therefore never evaluates the rejected measurements for immediate critical evidence. A silence tick interrupts feature windows without clearing the tracker.

Two independent probes exercised this boundary.

- A sustained 66 °C input at two-second cadence after head 65 first reached CRITICAL at new sequence 66, **130 simulated seconds** after the first new reading. A delayed sequence 1 after head 80 was interpreted as a possible restart.
- The [firmware-style sweep](../validation/d04/restart.py) covered every prior head 1–130 with 20 s of explicit silence, OFFLINE state, unavailable MQ-2 during warmup and a ten-sample 66 °C pulse. Heads 1–9 delayed detection, 10–65 missed the entire pulse and 66–130 accepted the first new sample. Reopened v2 checks matched at 9, 10, 64, 65 and 66. The 56 misses describe selected boundaries, not field prevalence.

The [existing provisional restart test](../tests/test_monitor.py#L71) starts at 101 and checks an already-open alert. It cannot expose the earlier overlap. This illustrates why the previously reported 478 passing cases do not establish restart safety.

![Restart boundary and review delay distributions](../validation/d04/results/timing.svg)

## Detection experiment

**Scope.** 240 seeded replicate blocks × 7 interleaved three-room trials × 3 rooms = **5,040 room streams**, 1,680 trials and 3,600 labeled hazard intervals. Each stream had 112 scheduled ticks at 2 s. There were 564,480 scheduled opportunities, 555,360 delivered readings, 1,440 late rows ignored and 553,920 scored decision rows including 6,720 invalid records. Missing intervals remain in the event denominators. The experiment used 21 deliberately balanced families, not a natural prevalence sample.

The independent generator used seeds from 9,400,000, seven rotating room assignments per block and a shared latent waveform for matched perturbations. Each trial used fresh state and ASCII `DATA` through the existing decoder and `Runtime.process`. Only synthetic source, room, values, sequence and elapsed time were supplied. The [protocol](../validation/d04/README.md#generator-specification) specifies amplitudes, distributions, missing data and timing. Settings retained the native thresholds with three-room capacity, explicitly falling optical response and the original review policy.

**Definitions.** Rule review means WARNING or CRITICAL. WATCH is an incident but falls below review. ML alone denotes two qualifying scores, with abstention counted as no flag. Hybrid preserves every rule review and permits additional ML review with rule support. The primary label is an active fire-like or gas-only interval. The original ML label excludes gas alone. A negative interval is only a script label. In particular a gas-rail critical override can be appropriate. FP rows include intentional peak retention after the scripted end.

### Per-reading confusion matrices

[Full matrices, case counts and intervals](../validation/d04/results/simulation.json). Positive means review on the combined target. Rates in percent, F1 on 0–1.

| Screen | TN | FP | FN | TP | FPR | FNR | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rules | 427,894 | 40,735 | 28,408 | 56,883 | 8.69 | 33.31 | 58.27 | 66.69 | .622 |
| ML alone | 462,603 | 6,026 | 33,929 | 51,362 | 1.29 | 39.78 | 89.50 | 60.22 | .720 |
| Hybrid review | 426,287 | 42,342 | 24,871 | 60,420 | 9.04 | 29.16 | 58.80 | 70.84 | .643 |

The row-level F1 intervals were [.615, .630], [.716, .724] and [.636, .649] respectively. The seemingly stronger ML-only F1 conceals just **8 of 240 gas-only starts** and complete abstention on certain failure profiles. It gives no basis to replace rule authority.

### Event detection, latency and consistency

A match requires the first rising review edge in the correct room during the half-open truth interval. A held prior positive cannot earn a second match. Compare [isolated replay](../validation/d04/results/paired.json). Delays include lost time and exclude misses. Intervals use 2,000 percentile bootstrap resamples of the 240 complete blocks, seed 940, preserving matched signals, repeated incidents and room dependence. They quantify variation under this generator only.

| Screen | Matched / 3,600 | Event recall (95% interval) | Median / P95 / P99 delay, s | Outside starts / negative room-hour |
|---|---:|---:|---:|---:|
| Rules | 2,639 | 73.31% (72.17–74.42%) | 8 / 24 / 24 | 2.07 |
| ML alone | 2,407 | 66.86% (66.56–67.17%) | 2 / 22 / 25.88 | 4.23 |
| Hybrid | 2,658 | 73.83% (72.72–74.92%) | 4 / 22 / 22 | 3.97 |

- Of 2,638 jointly matched events, the median paired hybrid lead was 2 s. Net event recall improvement was **0.53 percentage points** (95% interval +0.31 to +0.78). On one hot-offset case an already-active hybrid review overlapped onset, losing a new edge without vetoing a rule. Rules had zero additional in-interval starts, hybrid 27 and ML 68.
- Rules and hybrid matched 441 of 480 repeated intervals. All 39 remaining intervals had overlap without a new edge. In the simultaneous rapid, gradual and gas trio all three opened an incident in 240/240 trials. All three reached rule review in 133 and hybrid review in 134.
- Gas-only opened incidents in 240/240 trials and reached rule review in 133. Normal controls had zero review starts. A two-tick transient triggered hybrid review in 240/240 versus 0/240 with rules. Across 1,680 fully negative streams, 539 had rule review and 951 hybrid. The denominator for outside starts was 260.35 scheduled negative room-hours.
- From incident open to each escalation, 1,208 transitions had median 4 s, P95 38 s, P99 44 s. For review active at interval end, first observed rule clearance had median 6 s and P95/P99 26 s among 2,398 clearances. Hybrid had 2,399 clearances with the same quantiles. Each arm had 280 censored windows (220 hot, 21 noisy, 39 repeated). Excluding them understates recovery difficulty.
- All 23,740 transitions matched the injected room and timestamp. **100% software attribution** assumes correct upstream labels. There were 3,955 opens, 3,714 closes and 241 active at end. Per-trial identity, transition and closure checks passed. IDs are scoped to independent trials, not tested for global uniqueness across intentional replays.
- Zero detected rule snapshot differences on paired inputs. A second pass replayed all rooms separately, matched the original wire/tick fingerprint and reproduced all 336 family-level row and match counters. This tests isolation and aggregate reproducibility, not physical room registration or every replay timestamp.

![Matched hazard starts and negative-stream burden](../validation/d04/results/outcomes.svg)

## Advisory ML robustness

The [original model](day1-results.md) matched approved SHA-256 `38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`. The verified JSON contains 32 trees, seed 104, cutoff .25 and 32 causal features. [Training](../src/detection_engine/research.py) calculates imputation and splits from training rows and selects the model and cutoff on validation. The original train/validation/test partitions had 450/120/150 runs and 1,828/64,972, 493/17,263 and 680/21,402 positive delivered rows respectively. All 720 seeds, run IDs and room labels were distinct. Manifest and split hashes matched. Shared generator patterns can still leak family cues across partitions. Day 1 test and Day 2 final results were previously consumed. This generator uses fresh scripts and seeds, not a blind physical holdout.

- For the fire-only target, standalone ML had TN 469,289, FP 6,060, FN 27,243, TP 51,328 and F1 .755. Scores were available for 540,480 of 553,920 rows, but only 65,131 of 78,571 fire-like rows. The ML and rule flags differed on 53,026 rows (9.57%). Hybrid added 5,144 positive rows without changing any rule decision.
- **Calibration.** On scored rows only, Brier score .02984 and ten-bin expected calibration error .02512. In the .40–.50 bin mean score was .442 versus .678 positive frequency (4,867 rows). The lowest bin contained 454,047 scores. The global average hides local errors and abstention. Scores are unsuitable as physical fire probabilities.
- **Controlled sensitivity.** Masking each eight-feature sensor block on the same 53,404 scored snapshots flipped the raw .25 cut 2,934 times for temperature, 1,784 gas, 749 optical and 253 humidity. Mean absolute score changes were .0614, .0363, .0243 and .0059. This isolates the scorer, bypassing eligibility and sequence logic. Actual unavailable-channel traces were tested separately.
- **Shift.** Relative to 240/240 rapid matches, ML lost seven on hot baseline, four after initial loss, one with delayed packets and all 240 on missing or invalid challenges. Opposite optical response was masked by strong temperature and gas signals. The experiment does not establish polarity invariance. No refit, new policy selection or change to the pinned model occurred.

## Reliability and delivery

[Fault results](../validation/d04/results/faults.json) cover nine local probe groups with 0 unexpected assertion failures. Deliberately observed failure modes are recorded above. All SQLite work used newly created temporary paths.

| Injection | Observed result |
|---|---|
| Child terminated after staging, after commit before promotion, or after receiver persistence before local ACK | Intentional exits 71/72/73. Restored 24/27/27 rows, correct committed prefix and active-state semantics. Each replay ended with 27 distinct receipts, no outstanding rows and successful integrity check. The first case required replay of the uncommitted input. |
| Delayed ACK, receiver commit followed by connection loss, then unavailable service | 120 local decisions identical to the independent runtime during blocked ACK. All three incidents opened and closed. Four admitted and 134 deferred. Two explicit resumes, 140 calls for 138 unique receipts. Fast mock drained in 1.64 s at 84.35/s with a 100/s test ceiling. |
| Wrong key, stale and duplicate completions | One invalid ACK deferred, two stale results ignored, one retry acknowledged. Duplicate, late-fill and out-of-order input probes were ignored. |
| Concurrent SQLite owner | Second writer denied after 1.13 s. Original owner continued and active incident survived reopening. |
| Three ledger writers, quota and storage faults | At test cap 60, exactly 54 telemetry and six incident charges succeeded. 26 ordinary reserve stops and nine cap stops. Locked ledger blocked charges. Exhausted dispatch paused while three rooms reached critical, one admitted and 66 deferred. |
| Boundary and configuration | Unregistered room, wrong source and different acquisition rejected. Oversized, non-ASCII and malformed frames classified separately from invalid measurements. Wrong model pin fell back to rules. |

[SQLite v2](../src/detection_engine/outbox_v2.py) is opt-in. Its cap limits admission, not total retained storage. Legacy v1 behavior differs. Power removal, permanent disk failure and receiver-side durability were not reproduced. Local decisions survived the tested cloud interruptions subject to functioning local storage. The current serial CLI is still local-only. No end-to-end physical/cloud claim follows.

## Three-room capacity and cost

[Benchmark samples](../validation/d04/results/performance.json) used three interleaved rooms, 5,400 two-second ticks each, 36 scripted critical episodes and telemetry every reading. Each profile covers three **simulated** hours. Timings are sequential trials, not wall-clock endurance. Throughput includes generation and decoding. Latency measures `Runtime.process` on readings, excluding generation and silent ticks. CPU is process time divided by elapsed time as a percentage of one core.

| Profile | Calls/s | P50 / P95 / P99, ms | Max ms | CPU | Ingest wall s |
|---|---:|---:|---:|---:|---:|
| Rule, memory | 5,852 | .131 / .232 / .355 | 3.12 | 96.0% | 2.77 |
| Hybrid, memory | 4,971 | .151 / .298 / .437 | 2.41 | 98.3% | 3.26 |
| Bound hybrid, v2 WAL FULL | 960 | .830 / 1.549 / 3.969 | 15.64 | 75.7% | 16.87 |
| Bound v2 with four lost samples every 120 s | 975 | .811 / 1.734 / 5.679 | 179.48 | 71.0% | 16.62 |

The loss profile includes 1,080 silent calls and 15,120 readings. Both durable profiles used 256 admission slots to force deferral. At 30 and 180 minutes outstanding counts grew from 2,730 to 16,350 and 2,772 to 16,602. File sizes including sidecars grew from 7.08 to 22.86 MiB and 7.25 to 23.30 MiB. Samples at half-hour boundaries do not guarantee the true peak. Closed files remained 18.92 and 19.30 MiB after drain. Reopens took .83 and .91 s. Synchronous local mock drains acknowledged 874 and 763 events/s with zero residual rows. These rates exclude cloud latency, quota checks and the operational throttle.

At the default ceiling of three starts/s, 16,350 queued events alone need at least 90.8 minutes in ideal conditions. Thirteen one-second bursts of three calls to [poll](../src/detection_engine/background.py#L101) over 12 seconds produced only 13 starts and 12 collected ACKs. Owner polling coalesces during the inter-request interval. A nominal rate setting alone cannot guarantee a shrinking backlog. The earlier 21,563-document dashboard fixture used bulk seeding and cannot establish sustained sender performance.

### Projected demand only

[Frequency sweep](../validation/d04/results/quota_curve.json) counted real envelope generation with no dispatch. Add one marker and 720 nominal 15-second status publications. All profiles retained 36 opens. This is requested work before enforcement, not provider usage. The no-loss and four-loss/120 s counts matched persisted receipts.

| Loss period across all rooms | Two consecutive missing | Three missing | Four missing |
|---|---:|---:|---:|
| 120 s | 17,587 | 17,593 | 17,323 |
| 60 s | 18,091 | 18,100 | 17,569 |
| 30 s | 19,141 | 19,150 | 18,067 |

No-loss demand was **17,071** writes, leaving 929 of the configured 18,000 and only 829 before the 100-unit priority reserve. Three skipped samples every 30 seconds reduced telemetry to 12,960 but added 3,234 health and 2,163 severity documents. This explains why fewer readings can cost more. The high case exceeds the local cap by 1,150 before retries.

The no-loss viewer projection is about 17,071 document updates, up to 17,143 counting incident overlap separately. A full first attachment has up to 245 slots. One additional history page asks for at most 60. A fresh reporter adapter per status plus the sender implies about 721 marker lookups on the ideal path. Metadata requests, empty results, cache behavior, retries, replacement documents, duplicate checks and reconnections can change actual reads. No plan, quotas or billing were queried.

### Dashboard measurement

[Dashboard results](../validation/d04/results/dashboard.json) used an ordinary production build and an isolated headless Chrome 158 profile over loopback. Build took 6.65 s. Main JS was 776,160 bytes (233,438 gzip), lazy viewer JS 561,745 (171,434 gzip), CSS 28,092 (7,203 gzip). First contentful paint was 544 ms in one local startup. After four warmups, 40 alternating Overview/history navigations took 33.35/49.61/49.98 ms P50/P95/P99 to the two-frame check. A separate 2,000-iteration Node projection at 243 slots took .0136/.0368/.0576 ms. Projection excludes decoding, hashing and React. Browser timing excludes live listeners and remote fonts, and does not measure final chart animation or user-perceived latency on other devices.

## Security and architectural review

- The [operational rules](../../firestore.operational.rules) require the default database, verified password sign-in and matching reader, stream and session claims. Event queries require a limit ≤60. No client write grant was found. The [demo rules](../../firestore.rules) are separate. This session used static review and offline mocks. The prior loopback rules result is historical. No live rule, account, API, region or index verification.
- [Commission](../src/detection_engine/operational.py) is disabled by default, rejects conflicting target/emulator settings and requests short-lived impersonation of distinct principals. [Status publication](../src/detection_engine/firestore_emulator.py#L65) uses an unconditional set and may create a marker. The documented reporter needs create and update plus read and metadata permissions. Client rules cannot restrict privileged server writes. See the [accepted IAM review](operational-firebase-readiness.md). Session checks and unkeyed checksums support consistency rather than authentication against a privileged writer.
- [Viewer configuration](../../src/commissioning.ts) selects public fields and validates the session. [Origin comparison](../../src/Emulator.tsx) and release gating precede initialization. Emulator settings target localhost. Browser tests confirmed rejection of an unconfirmed or mismatched report and expiration precisely at 35 s. A valid wall-time calculation alone cannot establish freshness after a clock jump.
- [Dependency and release checks](../validation/d04/results/checks.json) matched all 56 Python pins and direct npm versions. Of 933 npm lock entries, the six without individual URLs or integrity hashes were bundled optional subpackages. Five entries declared install scripts. No online vulnerability feed was consulted and no absence of CVEs is asserted. Day 2 archive, manifest and 20 wheels matched prior trust pins. That offline kit predates current continuity behavior.
- The [deployment roadmap](day3-final-handover.md), [service-first scope](service-first-policy.md) and [Day 4 handover](day4-batch-a.md) govern interpretation. Older v1 and proposed v2 documents describe different stages. The standalone UI simulates telemetry. It cannot verify operational notification, action or actuator delivery.

## Reproducibility and run ledger

Windows 11 build 26300, Python 3.13.14, psutil 7.2.2, Node 24.13.0, Vite 7.3.8, eight logical CPUs, 32,305 MiB RAM, approximately 14 GiB available at preflight. Three simulation processes, up to three ledger threads, one SQLite owner per runtime. Timings below are actual internal elapsed times. Parent CPU and peak working sets exclude subprocesses. Runs may overlap.

From `detection-engine` with `PYTHONDONTWRITEBYTECODE=1` and `PYTHONPATH` set to its `src` directory, the exact Python command for each row was `.\.venv\Scripts\python.exe -B validation/d04/FILE validation/d04/results` with FILE replaced by the listed filename. Simulation also set `OPENBLAS_NUM_THREADS=1`. The dashboard command from repository root was `node --experimental-strip-types detection-engine/validation/d04/dashboard.mjs detection-engine/validation/d04/results`.

| FILE | Exit | Wall s | CPU s | Peak MiB | Evidence |
|---|---:|---:|---:|---:|---|
| simulation.py | 0 | 64.37 | 179.61 worker tasks + .66 parent | 62.45 parent, largest worker 41.07 | simulation.json |
| bench.py | 0 | 81.92 | 57.09 | 53.02 | performance.json |
| faults.py | 0 | 18.31 | 1.61 | 56.51 | faults.json |
| restart.py | 0 | 1.41 | 1.22 | 40.67 | restart.json |
| dashboard.mjs | 0 | 10.00 | unmeasured | 684.92 Node only | dashboard.json |
| paired.py | 0 | 141.42 | 137.25 | 49.68 | paired.json |
| checks.py | 0 | 3.62 | .16 | 74.67 | checks.json |
| figures.py | 0 | unmeasured | unmeasured | unmeasured | outcomes.svg, timing.svg |
| quota_curve.py | 0 | 31.61 | 30.88 | 48.52 | quota_curve.json |

`checks.py` ran `python -B -m pip check`, `python -B -m pytest -q -p no:cacheprovider --tb=short tests/test_monitor.py tests/test_commission.py tests/test_session_status.py` and `node --experimental-strip-types --test --test-reporter=tap tests/dashboard_status.test.mjs tests/commissioning.test.mjs`. All exited 0. **63 Python and 9 Node tests passed with no failures or skips.** These are targeted controls for the new findings, not a new 478-test regression. The sandbox initially blocked Store Python. Runs used the approved local interpreter. PowerShell could not parse the root npm lock key, so the dependency check used Python JSON and Node. No validation suite required weakening an assertion.

**File inventory.** This document and `detection-engine/validation/d04/` are new. That folder contains `README.md`, `common.py`, the nine executable files in the table and the ten evidence files under `results/` listed there. No tracked file was edited. Disposable databases, mock receipts, Chrome profile and production build were outside the evidence folder. No source stream or private export was saved.

## Next controlled experiments

1. Before any authorized hardware trial, agree on boot identity, restart uncertainty reporting, recovery semantics and transport trust. Add the early reset sweep and delayed old-sequence controls to acceptance criteria.
2. Under separate supervision, verify real cadence, dropouts, restarts, gateway mapping and optical direction per room with synchronized independent timestamps. Include unobserved rooms and blinded nuisance periods.
3. Have the institution approve reference instrumentation, controlled stimuli, stop criteria and independent ground-truth annotation. Separate devices, rooms and days between development and held-out evaluation. Report missed intervals, censoring, nuisance burden and latency by room.
4. Validate actual storage interruption, offline recovery, viewer time skew and sustained ingestion on the intended equipment before extrapolating from this workstation. Any live cloud measurement remains a separate owner-controlled decision.
