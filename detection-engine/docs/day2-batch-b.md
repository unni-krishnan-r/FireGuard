# FireGuard | Day 02 Batch B execution report

15 December 2026 | Member 1 | Offline detection intelligence

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

[Protocol](day2-protocol.md) | [Machine-readable results](day2-results.json) |
[Day 01 reference](day1-results.md) | [Batch A verification](day2-batch-a.md)

## A. Executive summary

Keep the original hybrid default. Offer **persistent** as an opt-in review
experiment. Requiring a third consecutive high score for extra hybrid reviews
removed 11 of 70 nuisance starts on the independent final streams (15.7% net)
and 42 of 145 under shift (29.0% net). Both hybrids matched the same 92/100
and 74/80 scripted events respectively. Neither changed monitor incident IDs,
severity or recovery. The cost was lower delivered-row recall and longer delay.
One gradual shifted event took an extra 19.82 simulated seconds to flag.
This result supports further experimentation, not replacement of the default.

![Paired nuisance, latency and event results](day2-review.svg)

## B. Starting state

D:\rep\FireGuard on main at `1d66441a005dd34ddea26800afffbd2b14c199d5`.
Batch A changes were already present in advisory.py, research.py, test_release.py,
test_forest.py and day2-batch-a.md. In the existing project environment,
190 tests passed in 4.81 s and pip check found no broken requirements.
The Day 01 rule, ML and hybrid references had 10, 6 and 16 nuisance starts
and each matched 20/20 events. Those figures describe the earlier simulator
only. No candidate was fitted or scored against that historical test data.

## C. Source and artifact preservation

Verified the Batch A archive against its recorded SHA-256 and all 56 member
digests. Only three tracked members differed in the working tree, exactly the
Batch A edits. Captured those plus the two added Batch A files in a separate
58-member [snapshot](../generated/backups/D02B-20261215-155236/source.zip)
with [SHA256SUMS](../generated/backups/D02B-20261215-155236/SHA256SUMS).
The pre-B archive SHA-256 is
`e3572942537ec464f4b30e87c6ca851a9864cf443c44f3255c4a9e2ca28cd35f`.
Reread the ZIP, compared the exact file list and hashed every member. The
allowlist includes the original settings, docs, tests, model, training metadata,
corpus and verified evaluation outputs. Archives and raw outputs are local
ignored files. Final hash checks confirmed all historical lab artifacts intact.

## D. Nuisance mechanisms

The original development replay, before changing advisory logic, produced
23 hybrid nuisance starts. Eight were gas ADC 4095, alone or with a clipped
optical channel. One further gas excursion crossed the critical limit. All 14
remaining starts involved ML and exactly one contributing sensor (11 gas,
three temperature). Validation had 22 such starts (15 gas, seven temperature).
For example, a single gas rise produced ABS, DEVIATION and TREND on the same
sample. Three evidence items still represent one sensor.

* **Quality and interpretation.** The decoder separates unavailable sentinels,
  invalid measurements and valid numeric endpoints. ADC 0/4095 clears the
  affected feature window, prevents ordinary support and baseline learning,
  and sets degraded health. Gas 4095 still meets the immediate critical limit
  of 2100. The critical check deliberately precedes usability filtering.
  Optical saturation alone has no configured critical threshold. There is
  no reliable basis here to label a rail as a fault or a confirmed hazard.
* **Sensitivity and corroboration.** The bounded 20 s window uses elapsed-time
  regression and net change, with at least four valid points. Relative deviation
  uses a median/MAD reference with floors after 16 admitted samples. Evidence,
  interruptions and active incidents freeze adaptation. Absolute and trend
  evidence can appear before readiness. Humidity supplies context. Opposing
  deviations mark conflict without erasing other evidence. A persistent
  single-channel excursion can open WATCH after three readings. Two sustained
  channels raise WARNING. An immediate critical rule bypasses both waits.
* **ML generalization.** The uncalibrated score can stay high for an isolated
  heating or gas ramp resembling part of a training sequence. The original
  advisory needed two high scores and just one current contributor. It can
  therefore trigger before rule persistence or without a WARNING. Under shift,
  123/145 original and 84/103 selected nuisance starts occurred without a ready
  baseline. This is an association, not proof that readiness caused the errors.
* **Lifecycle and evaluation.** The monitor holds peak severity until four
  qualifying clean observations with sufficient quality and baseline eligibility.
  Gaps interrupt windows and streaks. Missing or conflicting data can delay
  recovery. The advisory cannot open or close an incident. A review that begins
  during cooking before a mixed hazard can count as both a nuisance start and
  a later missed onset. Counting flags alone would hide this distinction.

## E. Frozen experimental design

[Protocol v1](day2-protocol.md) and generator were frozen before selection.
The [manifest](../generated/d02b/data/manifest.json) includes family counts,
individual seed, room and run membership, file digests and protocol/generator
hashes. Manifest SHA-256 is
`59588437f3a8c28b0640354674ad6910407d3f718b0ca9a6a69ca614bb2e0278`.
A separate identity-only check against the 450/120/150 historical partitions
found 1,368 distinct values each for room, seed and run across all seven
partitions. A clean temporary generation reproduced the four streams and
manifest byte for byte.

| Split | Seed block start | Runs | Events | Scheduled | Delivered | Positive rows | ML scored | Negative h |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| development | 8200000 | 96 | 40 | 15360 | 15083 | 1365 | 14784 | 7.87 |
| validation | 8210000 | 120 | 50 | 19200 | 18859 | 1699 | 18559 | 9.96 |
| final | 8220000 | 240 | 100 | 38400 | 37658 | 3392 | 36976 | 19.58 |
| shift | 8230000 | 192 | 80 | 30720 | 28612 | 2571 | 27938 | 15.80 |

Each of 24 families has 4/5/10/8 repetitions respectively. Each run gets a
fresh source, room, monitor and independent seeded schedule of 160 ticks.
The 15 non-hazard and nine hazard families include two intervals per recurrent
run. Ground truth follows scheduled intervals independently of detection.
No dropped bytes or labels enter the detector. Time advances on silence.
Temperature, humidity and ADC values are scripted stress signals with
overlapping amplitudes and decays, not physical measurements.

Nominal cadence varies from 1.6 to 2.5 s. Within-run jitter spans +/-24% or
+/-55% under shift. Shift also broadens baselines, raises the noise multiplier
from 0.4-1.2 to 1.4-2.8, lowers the strength range from 0.62-1.23 to 0.38-0.91,
injects channel loss and increases background drop probability from 0.6% to
5.5%. Scripted outages are additional. See [stress.py](../src/detection_engine/stress.py)
for per-family draws. All groups share templates. Seed independence does not
establish independence from simulator assumptions.

## F. Policies

The same monitor supplies all policies. **rule** is WARNING or CRITICAL.
**ml** is an offline comparison requiring two consecutive eligible scores
at least 0.25. **original** retains all rule positives and adds ML with a
current contributor. **persistent** requires three such high scores and
at least one currently usable contributor for the added review.
**corroborated** requires two high scores and two distinct usable current
contributors. Every hybrid retains every rule positive. A score requires
two usable primary channels. Suspect or missing inputs cannot establish
safety. Abstention is counted as no ML flag in delivered-row metrics.

## G. Changes

Added two diagnostic reasons for saturated critical evidence with or without
separate usable support. They preserve the same rule action and degraded health.
Kept the advisory streak room-local and bounded at two or three. Low scores,
ineligibility and outages break accumulated votes. Extra review configuration
does not alter the raw ML comparison or incident state. Runtime, demo, replay
and benchmark accept `--review-policy`. Original remains the default.
The separate experiment runner hashes all package source, settings, inputs
and development results, checks the decision on final entry and creates an
exclusive consumption marker before any final scoring.

## H. Selection and justification

| Set | Review | Matched | Nuisance | Duplicates | Median s | P95 s | F1+ (%) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| development | rule | 39/40 | 10 | 0 | 12.76 | 27.46 | 68.71 |
| development | ml | 34/40 | 20 | 5 | 7.55 | 25.71 | 79.90 |
| development | original | 37/40 | 23 | 0 | 7.28 | 25.65 | 70.87 |
| development | persistent | 37/40 | 21 | 0 | 9.11 | 27.50 | 69.91 |
| development | corroborated | 38/40 | 13 | 1 | 10.60 | 25.63 | 70.89 |
| validation | rule | 50/50 | 11 | 0 | 11.33 | 24.67 | 69.57 |
| validation | ml | 46/50 | 27 | 14 | 6.48 | 23.87 | 81.80 |
| validation | original | 47/50 | 33 | 1 | 6.40 | 23.02 | 70.54 |
| validation | persistent | 47/50 | 31 | 1 | 8.35 | 24.52 | 69.85 |
| validation | corroborated | 50/50 | 15 | 2 | 7.38 | 22.77 | 71.88 |

The predeclared gates required preservation of every original event match,
fewer nuisance starts and increases in median/P95 delay no greater than
2.5/5 s on **both** D partitions. Corroboration had the largest nuisance
reduction but increased development median delay by 3.32 s. Persistence
passed all gates. It lost some record-level F1 and offered only a small
validation reduction. The choice was written to
[selection.json](../generated/d02b/selection.json) before opening final
performance results. Its SHA-256 is
`5b782bea28a3694b288b1333cf87a390aa83d7d1fdfcdb2a301d042a69b50fba`.
No rejected policy was evaluated on E/F. No rule change was justified, so
a single rule row represents both versions throughout.

## I. Independent final record metrics

All 37,658 delivered rows including missing/invalid values. Negative class
first, actual rows and predicted columns. Rates and F1 are percentages.

| Review | TN / FP / FN / TP | Precision | Recall | Specificity | F1+ | Macro F1 | Weighted F1 | FPR | FNR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rule | 31791 / 2475 / 535 / 2857 | 53.58 | 84.23 | 92.78 | 65.50 | 80.49 | 92.78 | 7.22 | 15.77 |
| ml | 33295 / 971 / 495 / 2897 | 74.90 | 85.41 | 97.17 | 79.81 | 88.83 | 96.22 | 2.83 | 14.59 |
| original | 31571 / 2695 / 266 / 3126 | 53.70 | 92.16 | 92.14 | 67.86 | 81.69 | 93.03 | 7.86 | 7.84 |
| persistent | 31615 / 2651 / 342 / 3050 | 53.50 | 89.92 | 92.26 | 67.08 | 81.28 | 92.92 | 7.74 | 10.08 |

Persistence removed 44 false-positive rows but also 76 true-positive rows.
Recall fell by 2.24 percentage points. Fewer review starts did not yield
better positive F1. The rule-only and ML-only rows are comparators.

## J. Independent final events and recovery

| Review | Matched | Missed | Missed with overlap | Nuisance | Per negative h | Duplicates | Median s | P95 s | Max s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rule | 99 | 1 | 1 | 31 | 1.58 | 0 | 12.31 | 30.25 | 42.68 |
| ml | 87 | 13 | 8 | 65 | 3.32 | 22 | 6.49 | 29.28 | 40.75 |
| original | 92 | 8 | 8 | 70 | 3.58 | 1 | 6.41 | 28.00 | 40.75 |
| persistent | 92 | 8 | 8 | 59 | 3.01 | 1 | 8.38 | 28.20 | 42.68 |

Delay starts at scripted onset and includes lost transmission time. Negative
hours exclude scripted hazard intervals but include silence. Nuisance counts
are review rising edges outside those intervals. Duplicates are subsequent
starts in a matched interval. There is no grace window or free credit for an
already-active flag. Delay percentiles use matches only. Among 92 common
matches, 75 were later under persistence, 17 unchanged and none earlier.
The paired median increase was 1.94 s and the maximum 2.73 s. The six slowest
selected starts were all onsets during communication interruption.

The recovery table shows the first delivered false flag at or after end, for
reviews active immediately before end. Silence holds the previous flag.
Censor at next onset or run end. This measures review persistence and does
not label the environment safe.

| Set | Review | Active at stop | Observed off | Censored | Median s | P95 s | Max s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| final | rule | 100 | 97 | 3 | 21.93 | 37.10 | 46.12 |
| final | ml | 95 | 95 | 0 | 12.73 | 24.22 | 33.93 |
| final | original | 100 | 97 | 3 | 21.93 | 37.10 | 46.12 |
| final | persistent | 100 | 97 | 3 | 21.93 | 37.10 | 46.12 |
| shift | rule | 77 | 32 | 45 | 32.20 | 126.60 | 134.51 |
| shift | ml | 75 | 74 | 1 | 8.14 | 23.44 | 35.57 |
| shift | original | 80 | 35 | 45 | 28.05 | 126.59 | 134.51 |
| shift | persistent | 80 | 35 | 45 | 28.05 | 126.59 | 134.51 |

Final monitor totals were 173 opens (90 inside and 83 outside scripted
intervals, including WATCH), 128 escalations, 169 closes and four active
at end. All 62 active incidents entering a loss block survived until return
across 256 total loss blocks. These figures are shared by the hybrid arms.

## K. Scenario errors

Nuisance starts by scenario. R = rule, M = ML comparison, O = original hybrid,
P = persistent hybrid. Positive families can have starts outside their events.

| Family | Final R / M / O / P | Shift R / M / O / P |
| --- | --- | --- |
| active_outage | 0 / 2 / 0 / 0 | 0 / 1 / 0 / 0 |
| cooking | 0 / 12 / 9 / 7 | 0 / 25 / 15 / 9 |
| drift | 0 / 0 / 0 / 0 | 0 / 17 / 13 / 8 |
| dual_rail | 10 / 0 / 10 / 10 | 8 / 16 / 9 / 9 |
| gas | 2 / 5 / 6 / 4 | 6 / 15 / 10 / 9 |
| gas_rail | 10 / 0 / 10 / 10 | 8 / 1 / 8 / 8 |
| gradual | 0 / 1 / 0 / 0 | 0 / 25 / 2 / 1 |
| hazard_rail | 0 / 5 / 0 / 0 | 0 / 2 / 0 / 0 |
| invalid | 0 / 0 / 0 / 0 | 0 / 14 / 9 / 5 |
| mixed_hazard | 1 / 11 / 10 / 9 | 3 / 28 / 16 / 12 |
| mixed_nuisance | 4 / 9 / 9 / 9 | 2 / 13 / 10 / 9 |
| noise | 0 / 3 / 1 / 0 | 0 / 19 / 9 / 6 |
| onset_outage | 0 / 0 / 0 / 0 | 0 / 25 / 4 / 2 |
| optical | 0 / 3 / 3 / 2 | 0 / 14 / 5 / 3 |
| optical_rail | 0 / 0 / 0 / 0 | 0 / 11 / 0 / 0 |
| outage | 0 / 0 / 0 / 0 | 0 / 10 / 2 / 1 |
| partial_loss | 0 / 0 / 0 / 0 | 0 / 9 / 0 / 0 |
| rapid | 0 / 1 / 0 / 0 | 0 / 25 / 2 / 0 |
| recurrent | 0 / 1 / 0 / 0 | 0 / 21 / 0 / 0 |
| startup_hazard | 0 / 0 / 0 / 0 | 0 / 20 / 0 / 0 |
| steam | 0 / 0 / 0 / 0 | 1 / 32 / 9 / 7 |
| stuck | 0 / 0 / 0 / 0 | 0 / 16 / 1 / 0 |
| temperature | 4 / 12 / 12 / 8 | 3 / 35 / 15 / 13 |
| warmup | 0 / 0 / 0 / 0 | 0 / 30 / 6 / 1 |

Final misses by family were one mixed hazard for rules, eight mixed plus
five hazard-with-rail for ML, and eight mixed for each hybrid. All eight
hybrid misses were already active at onset and overlapped the script.
All ten final and eight shifted hazard-with-rail events had hybrid starts.
Final gas-only and dual rail families still accounted for 20 nuisance starts
per hybrid. The unchanged critical rule accounts for those starts.
The final temperature family fell from 12 to eight nuisance review starts.
Counts can exceed repetitions when a review drops and restarts.

## L. Independent distribution shift

A separate 28,612 delivered rows, with 2,571 positive rows. Compare arms
within this table. This population has different stimuli and exposure.

| Review | TN / FP / FN / TP | Precision | Recall | Specificity | F1+ | Macro F1 | Weighted F1 | FPR | FNR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rule | 20271 / 5770 / 637 / 1934 | 25.10 | 75.22 | 77.84 | 37.64 | 62.00 | 81.98 | 22.16 | 24.78 |
| ml | 24323 / 1718 / 692 / 1879 | 52.24 | 73.08 | 93.40 | 60.93 | 78.10 | 92.19 | 6.60 | 26.92 |
| original | 19921 / 6120 / 405 / 2166 | 26.14 | 84.25 | 76.50 | 39.90 | 62.91 | 81.79 | 23.50 | 15.75 |
| persistent | 20002 / 6039 / 466 / 2105 | 25.85 | 81.87 | 76.81 | 39.29 | 62.65 | 81.82 | 23.19 | 18.13 |

| Review | Matched | Missed | Missed with overlap | Nuisance | Per negative h | Duplicates | Median s | P95 s | Max s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rule | 71 | 9 | 6 | 31 | 1.96 | 0 | 15.30 | 49.80 | 72.14 |
| ml | 77 | 3 | 1 | 424 | 26.83 | 98 | 9.53 | 38.47 | 85.07 |
| original | 74 | 6 | 6 | 145 | 9.18 | 13 | 8.10 | 33.28 | 61.07 |
| persistent | 74 | 6 | 6 | 103 | 6.52 | 8 | 9.85 | 34.61 | 63.84 |

Rules missed three mixed, five recurrent and one startup event. ML missed
two rail hazards and one recurrent event. Both hybrids missed the same three
mixed and three second recurrent onsets. All six had overlap and pre-existing
review. Missed onset counts remain in the primary results. The original and
selected hybrids had no lost or gained event identities on either holdout.

Of 74 common shifted matches, 51 were later and 23 unchanged. The paired
median increase was 1.64 s. For gradual event `d02b-8230015/0`, first review
moved from 6.31 to 26.13 s, a 19.82 s increase. The stored stream shows an
unavailable optical channel and losses at +11.20 and +17.66 s that interrupt
vote accumulation. The original had a duplicate and persistence had none.
This is why lower duplicate counts alone can be misleading.

The monitor recorded 157 opens (69 inside and 88 outside), 75 escalations,
71 closes and 86 still active at run end. Of 1,642 loss blocks, 674 began
with an incident. All 671 with a return retained the ID and three ended
in silence with it still held. Startup occupied 15,954 rows and degraded
health 3,574. In 45 of 80 selected reviews active at event end, recovery was
censored. Different room baselines, intermittent loss, continued evidence and
strict clean-sample requirements can limit recovery. No rule was relaxed
to make these numbers smaller.

**Uncertainty.** As a descriptive check after evaluation, resampled whole
paired runs within each family 10,000 times with NumPy seed 2046, including
runs with zero starts. The central 95% bootstrap ranges for selected minus
original nuisance counts were -18 to -5 on final and -59 to -27 under shift.
They describe these synthetic mixtures only. Ten or eight runs per family
cannot characterize rare misses or the tails of field delay. Adjacent rows
and recurring events are correlated. No between-population causal estimate
or physical safety guarantee is implied.

## M. Safety verification

The evaluator checked each delivered snapshot for lost critical evidence,
rule vetoes, unequal scores across policies and inference failures. It also
checked incident identity during every loss block and on return. No assertion
failed. Final saturated critical observations split into 773 without and 233
with other usable support. Under shift those counts were 548 and 176. These
are rows, not incident counts. No saturated gas override was discarded.

The 19 new test cases cover low scores, exceptions, saturated critical
readings with and without corroboration, invalid measurements, multiple
unavailable sensors, conflict, learning, stale/offline onset, interrupted
recovery, repeat votes, room isolation, stream/replay agreement, event
boundaries, selection gates, write-once final execution and deterministic
development scripts. Existing rule-only fallback and telemetry tests remain
in the full suite. The opt-in mock demo processed 432 delivered readings
from 450 inputs, 432 inferences, zero inference failures, 28 mock
acknowledgements and no pending messages.

## N. Processing cost

The same first 48 development runs (7,680 scheduled inputs and 7,388 scored
rows) were predecoded. One warm pass preceded five timed passes using
perf_counter_ns. The runtime measurement includes monitor, advisory, inference
and counters. The standalone forest measurement uses prepared vectors. No
SQLite, queue benchmark, transport, generation or file decoding is timed.

| Code and policy | Median runtime us/input | Median forest us/score |
| --- | ---: | ---: |
| Pre-B original | 93.97 | 21.75 |
| Current original | 88.13 | 20.69 |
| Current persistent | 84.29 | 20.14 |

No material slowdown was visible in these runs. Separate processes, CPU
scheduling and cache effects make the apparent speedup inconclusive. Raw
five-pass samples are in generated/d02b/{before,control,after}.json.
No additional historical buffer is needed for the third vote.

## O. Files

* Updated src/detection_engine/{advisory,fusion,runtime,lab}.py, README.md
  and docs/release.md.
* Added src/detection_engine/{stress,day2,day2_metrics,day2_timing}.py,
  tests/test_day2.py, tools/day2_summary.py and docs/{day2-protocol.md,
  day2-batch-b.md, day2-results.json, day2-review.svg}.
* Local ignored [data and raw results](../generated/d02b/) contain the
  membership manifest, four JSONL datasets, per-arm nuisance evidence,
  individual event IDs, delays, recovery observations, selection, consumption
  marker, timing samples and demo. The [paired digest index](../generated/d02b/paired.json)
  links the two final result files to the selection. Its SHA-256 is
  `f1a97884a18a7baaeba2bf81c1cbcf45958bdd3d93dfb95f8791f5723dfa238b`.

## P. Commands and results

From D:\rep\FireGuard\detection-engine in PowerShell. These paths identify
the completed run. Use a fresh output root for a reproducibility replay.
Existing selection and result files refuse replacement. Replaying the same
seeds cannot constitute a fresh independent evaluation.

```powershell
$p = '.venv\Scripts\python.exe'
$m = 'generated/lab/fit/forest.model.json'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
$d = 'generated/d02b'
& $p -m pip check
& $p -m pytest -q
& $p -m detection_engine.day2 generate $d
& $p -m detection_engine.day2_timing "$d/data" $m $pin "$d/before.json"
& $p -m pytest -q tests/test_day2.py --tb=short
& $p -m detection_engine.day2 select $d
& $p -m pytest -q
& $p -m detection_engine.day2 final $d
& $p -m detection_engine.day2_timing "$d/data" $m $pin "$d/after.json" --policy persistent
& $p -m detection_engine.day2_timing "$d/data" $m $pin "$d/control.json" --policy original
& $p -m detection_engine demo --model $m --sha256 $pin --review-policy persistent --out "$d/demo"
& $p tools/day2_summary.py $d docs
& $p -m pytest -q tests/test_day2.py --tb=short
& $p -m pip check
& $p -m pytest -q -k TEL-F
& $p -m pytest -q
```

Initial generation invoked `stress.generate(Path("generated/d02b/data"))`
through the project interpreter. The equivalent generate CLI above was
verified with a temporary output root. The before timing ran after adding
the generator and timing harness, before touching the detection path.
Reproducing that measurement requires those two modules alongside the
pre-B snapshot. Current original is the directly reproducible control.
Use a fresh summary directory instead of docs for a replay. The summary
script reads saved results only. Temporary regeneration reproduced the
summary and plot hashes and the SVG parsed as XML.

Pre-final regression passed 207 tests. The last two tests cover invalid
vote resets and selection-lock integrity using stubs. Final results were
**209 passed in 5.27 s**, 19 focused cases passed in 0.98 s, 22 original
TEL-F fixtures passed in 0.41 s, and pip check found no broken requirements.

## Q. Model and configuration

The unchanged README-pinned JSON model is
`generated/lab/fit/forest.model.json`, SHA-256
`38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.
Format fireguard-forest-1, implementation numpy-histogram-cart-v1, 32 trees,
depth limit 9, seed 104, 32 features, cutoff 0.25. The rules remain
offline-experimental-1 with falling optical profile. Protocol v1 records the
separate experimental policy names. All final package source hashes and
settings matched the selection record after evaluation. No retraining,
threshold search, preprocessing change or dependency update occurred.

## R. Errors, corrections and limits

The sandbox denied access to the Windows Store interpreter. Approved execution
used the existing .venv without changing Application Control. Two new test
fixtures initially failed. Constant humidity correctly activated stuck detection
before learning, and shared nested test dictionaries changed both comparison
delays. Alternating synthetic humidity and independent test values corrected
those fixtures. No production restrictions were removed.

Final and shifted sets are consumed. No retuning followed. The shifted delay
outlier, high unresolved incident count and lower row recall are unresolved
limitations. Any follow-up development needs fresh reserved seeds for a new
final claim. Short stress runs cannot determine whether unresolved conditions
would eventually clear. Reduced starts do not imply fewer monitor incidents.

## S. Git status

Same main HEAD, empty staged diff. Modified README.md, docs/release.md,
src/detection_engine/{advisory,fusion,lab,research,runtime}.py and
tests/test_release.py. Untracked docs/day2-batch-a.md, tests/test_forest.py
and the new Batch B files listed in O. research.py and test_release.py were
already modified by Batch A and unchanged here. No staging, commits, pushes,
branch changes, resets or merges. No changes outside detection-engine.
`git diff --check` passed with Windows line-ending conversion warnings.

## T. Recommendation for Batch D02-C

Keep the original control and separate opt-in persistent policy. Measure
SQLite-inclusive latency, restart retention, queue pressure and mock retry
costs with policy, effective mode, health and incident ID recorded separately.
Prioritize prolonged recovery and outages. Reserve a new evaluation cohort
before any further detection changes. No Batch C implementation was started.
