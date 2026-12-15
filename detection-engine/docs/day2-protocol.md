# Day 02 B experimental protocol v1 | frozen before development

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

Target is membership in a scripted hazard interval. A negative label says
nothing about real safety. A critical gas excursion outside an interval still
requires attention. No changes to thresholds, model, training or incident logic.

## Partition contract

* A/B/C are the existing seed 731 corpus (450/120/150 runs, seed ranges
  starting at 7310000, 7312000, 7314000). Keep these frozen. C was consumed
  on Day 01. Use only the existing pinned model and metadata from that work.
* D consists of development and validation. E is the independent final set.
  F is a separate challenge set. Assign before producing any samples.

| Split | First seed | Room building | Repetitions per family | Runs |
|---|---:|---:|---:|---:|
| development | 8200000 | 20 | 4 | 96 |
| validation | 8210000 | 21 | 5 | 120 |
| final | 8220000 | 22 | 10 | 240 |
| shift | 8230000 | 23 | 8 | 192 |

Use 160 scheduled observations per run, a unique sequential seed within
each block, one fresh room, source, clock, monitor and advisory state per run.
Use the same serialized streams across policies. Generate all splits and hash
files before development. Check uniqueness of seed, room and run ID. Never
feed scenario, seed, delivery plans, labels or future rows to a detector.

15 negative families cover drift, cooking, steam, temperature, optical, gas,
gas rail, optical rail, dual rails, stuck, invalid, noise, outage, warmup and
mixed nuisance. Nine positive families cover gradual, rapid, recurrent (two
events), active outage, onset outage, hazard with rail, mixed hazard, partial
sensor loss and startup hazard. Every family has irregular sampling, baseline
variation, noise, variable strength and timing. Include shared stimuli across
classes, ramps, decays, humidity interference, packet loss and unavailable
channels. Shift changes room offsets, weakens hazard amplitudes, increases
noise, cadence variation and loss. These are simulator stressors with shared
templates, not calibrated response models. The generator and manifests specify
exact schedules, random draws and partition membership.

## Fixed comparisons and decision rule

Use offline-experimental-1 with falling optical profile and the README-pinned
fireguard-forest-1 at 0.25. Score these paired screens on D.

1. Rules (WARNING or CRITICAL), unchanged in every arm.
2. ML comparison only, two consecutive eligible high scores.
3. Original hybrid, rule positive or ML positive with current rule support.
4. Persistent hybrid, rule positive or three consecutive eligible high scores
   with at least one currently usable supporting primary channel.
5. Corroborated hybrid, rule positive or original ML positive with at least
   two distinct currently usable supporting primary channels.

Rule overrides are unconditional. Candidate restrictions apply only to extra
review flags. Keep original ML-only output visible. Break advisory streaks on
gaps, invalidity, low scores or abstention. Improve explanation of saturated
critical evidence separately, without changing its action. No label-based
suppression or collapsing repeated starts after the fact.

Require no loss of any previously matched baseline hybrid event on either D
split, no rule veto and strictly fewer nuisance starts on each. Require increases
in median and P95 matched delay at most 2.5 s and 5 s respectively on each
(roughly one and two nominal sample periods with jitter). Among eligible arms
choose fewest validation nuisance starts, then duplicates, median delay and
simplest policy (corroborated, no extra streak length). Otherwise retain the
baseline. Record the decision and configuration hashes before evaluating E/F.
Run E and F once for the locked choice and references. Report regressions
without revising the candidate. Any further development needs fresh holdouts.

## Measurement

Use Day 01 delivered-row confusion and rising-edge definitions, extended to
multiple disjoint [onset, end) intervals per run. Include invalid and missing
delivered records, count ML abstention as no ML flag. Report TN/FP/FN/TP,
positive precision, recall, F1, specificity, FPR, FNR, macro and support-weighted
F1. Keep the previous review flag through silence. Match first in-interval
rising edge, count additional ones as duplicates, all outside as nuisance.
Already-active flags alone do not earn detection. Report overlap separately.
Delay is from scheduled onset, including loss, on matched events only. Retain
individual delays and report median, linear P95 and max. Normalize nuisance
by scheduled non-hazard room-hours including silence. For each interval active
on its last delivered in-event row (or held over loss), measure time to first
delivered false at/after end before next onset or censor at next onset/run end.
Also report monitor opens, escalations, closes, holds across dropped blocks and
incidents still active at end. Monitor includes WATCH and is shared across arms.
Track scenario errors, pairing by event, and coverage. Samples within runs are
correlated. Small event counts and simulator dependence limit inference.

Measure paired in-memory processing and advisory time on D, excluding SQLite
and dataset generation. Keep raw timings. Freeze outputs in new directories.
