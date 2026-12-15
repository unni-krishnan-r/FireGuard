# Offline release engineering guide

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

See [exact commands](../README.md), [results](day1-results.md), [frozen protocol](evaluation-protocol.md)
and [mock handover](member-2.md). These experiments do not implement evacuation,
operator acknowledgement, dispatch or hardware alarm control.

## Architecture

```mermaid
flowchart LR
    C[corpus.py independent plans] --> S[split by run]
    S --> T[train only]
    S --> V[validation only]
    S --> H[held-out test]
    T --> F[research.py bootstrap forest]
    F --> V
    V --> A[hash-pinned JSON artifact]
    H --> E[evaluation.py]
    A --> E
    X[synthetic / replay / injected mock] --> D[stream.decode]
    D --> M[monitor.py]
    M --> R[rule severity and health]
    M --> B[advisory.py]
    A --> B
    R --> U[runtime.py review summary]
    B --> U
    U --> Q[delivery.py checkpoint and outbox]
    Q --> K[mock ACK only]
```

The score path has no write access to incident transitions. `lab.py` dispatches
new commands. The previous CLI and [input contract](contract.md) remain available.
[Feature and rule reference](experiments.md) defines rolling windows, baseline
admission, hysteresis, evidence, quality states and clocks. Settings has an
unknown physical optical direction by default. The research artifact is for
the default synthetic falling profile only.

### Day 02 review experiments

`Config.review_policy` defaults to `original`. The demo, runtime, replay and
benchmark commands accept `--review-policy`. Only the extra hybrid flag changes.
`persistent` requires three eligible high scores and one usable contributor.
`corroborated` requires two high scores and two distinct usable contributors.
The latter failed the development delay limit. Both leave the two-score ML
indicator visible. The per-room streak is volatile and bounded at two or three.
Runtime health reports the configured policy. Check `effective` separately for
rule fallback. A rule-only run has no added ML review regardless of policy.

Critical ADC rails still trigger the override and degraded health. The additional
reason `CRITICAL_RAIL_WITH_SUPPORT` identifies current evidence on at least one
other usable primary sensor. `CRITICAL_RAIL_NO_USABLE_SUPPORT` leaves the
cause unresolved. Neither reason changes recovery or proves a hazard or fault.
The [paired experiment](day2-batch-b.md) measures review edges separately from
monitor incident IDs. The original training and evaluation commands continue
to use the Day 01 protocol.

## Data generation and evaluation

`corpus` creates one JSONL file per partition and a manifest. The unit of
assignment is a complete run with a unique seed and room, including its entire
window history. Each record in a file is one run with parameters, room,
seed, run ID, assigned scenario, timing, drift, intensity, background humidity
interference, fault window and a list of [seconds, raw DATA text, delivered,
target] rows. A false delivery flag advances the clock without exposing the
withheld measurements. The manifest contains experiment settings, counts and
SHA-256 digests. Keep it with the partitions. Use the same code and lock for
reproduction. No row-level shuffle across groups is performed.

The design defaults to seed 731, 150 ticks per run and all 15 existing
scenarios. The first two partitions use 30 and 8 repetitions and the last uses
10. Seed and room namespaces differ by split. Intervals vary from 1.6 to
2.4 seconds, with additional bounded jitter. Each run varies onset, duration,
room offsets, drift, strength, noise, optional steam interference and missing
or withheld readings. Odd test repetitions use lower amplitude, greater noise,
and higher outage and overlapping steam frequency. Warm-up extends beyond
these short runs. The generator uses shared signal templates, simple injected
faults, and a fixed optical response direction. A model may recognize the
generator itself. Even different room strings and seeds do not demonstrate
transfer to a real installation. The virtual baseline can absorb weak early
changes, and the positive label includes the scripted onset before a measurable
change. No real labels or hardware sessions are represented.

All runs start with a fresh monitor. Only current and trailing windows may be
used. For each of temperature, humidity, gas ADC and optical ADC, the ordered
features are the value, missing flag, stuck flag, rail flag, mean, population
standard deviation, least-squares trend and last-minus-first change. Unavailable
continuous features receive the per-column **training median** only in the ML
vector. The original reading and its quality remain intact. No location, seed,
scenario, sequence, virtual time, label, incident state or future value enters
the vector. At least two usable primary channels are needed to issue a score.
The three primary channels are temperature, gas and optical. Training includes
all delivered rows. Evaluation reports coverage and compares on the same
delivered rows. A skipped score contributes no ML flag, never a safe result.

The NumPy CART implementation uses a seeded bootstrap of the full training
row count per tree, random square-root feature subsets per node, up to 64
train-derived quantile cuts, six-row minimum leaves and maximum weighted
Gini reduction. Leaf positive fractions are averaged as uncalibrated scores.
The single-process implementation uses vectorized histograms instead of
spawning large parallel jobs. Selection compares 20 trees/depth 6 and 32
trees/depth 9 with thresholds 0.25, 0.45, 0.65 and 0.8. Selection maximizes
validation ML-screen F1. The validation ablation restricts inputs to the
current values and missing indicators. Test evaluation fits the fixed simple
stump on training only. No fitting uses test rows. Impurity importance can
favor continuous and correlated features and is not causal attribution.

`forest.model.json` contains the full trees as plain arrays, train medians,
32 ordered feature names, class order, threshold, model format, settings
version, polarity, split and manifest hashes, versions, seed, parameters and
importance. `metadata.json` omits the trees. `selection.json` contains trial
results and the selected artifact digest. The loader requires an independently
trusted SHA-256 pin and rejects files over 8 MB, wrong feature/class order,
unsupported versions, malformed or cyclic trees, invalid scores and nonfinite
values. It uses no pickle, joblib loading, dynamic code or custom object hooks.
A checksum is not a signature. Only load trusted local artifacts. Do not
trust a digest shipped alongside unknown model bytes.

## Operation and recovery

See [runtime diagnostics and recovery](runtime-recovery.md) for exclusive
ownership, failure boundaries, cold restart and outbox reconciliation. The
[integrated measurements](day2-batch-c.md) use separate disposable stores.

- `Config` validates mode, queue, retry and storage bounds. Hybrid falls back
  to rules on missing or incompatible models, changed feature settings,
  unsupported optical direction or scoring errors. Check effective mode and
  counters. Advisory needs two consecutive eligible high scores. The hybrid
  review flag combines WARNING/CRITICAL with advisory plus current rule support.
  It can add review flags without changing rule severity or alert lifecycle.
- Runtime inputs use synthetic virtual time or approximate per-room replay time.
  Replay of the seven-token CSV cannot reconstruct lost elapsed time. Do not use
  that mode to measure radio latency. Use opaque source names. The explicit
  [live command](gateway.md) owns one selected serial reader. Only injected
  mock devices have been tested. Timeout heartbeats tick expected and observed
  rooms. Serial records are processed immediately. The reader closes on exit.
  There is no unattended recovery worker.
- A single consumer drains the bounded queue. Manual submit returns false
  at capacity. The bulk consumer flushes then retries the same input. Counts
  of backpressure indicate flushes, not measured packet loss. Monitor admission
  refuses a new room at capacity rather than evicting an existing incident.
  Stop on storage or capacity failure and inspect the structured error. The
  counters are process-local. Normal exit and interrupt flush accepted work.
- SQLite is optional. For one writer it provides transactional checkpoint
  and pending-message commits, full synchronous writes and WAL. Room identity,
  order history, last contact, incident ID, peak severity and health are saved.
  Active incidents remain active. Baselines, candidate streaks and ML state
  restart cold to avoid stale learning. Health inspection shows committed
  status and a cold-start preview. It is not a fresh device heartbeat. For
  replay resume use the same source, data and time origin. Live restart would
  need a continuing elapsed clock. The prototype cannot reconstruct downtime
  or assign real boot identity.
- Each DB belongs to a single configuration and deployment context. A
  configuration digest, SQLite quick check, user version and per-row hashes
  catch common corruption. Refuse incompatible state; preserve the file and
  its WAL for investigation rather than silently resetting alerts. Checksums
  are not tamper protection and cannot detect every deletion. Use a locked
  local directory. Checkpoints contain source identifiers and alert metadata
  in plaintext. Keep logs, credentials, databases and generated files private.
- Outbox default capacity is 10,000 including dead rows. A full outbox rolls
  back the entire observation and stops the runtime. Drain or reconcile rows
  and replay from the last committed sample. Without durable upstream input
  loss is possible. See [delivery semantics](member-2.md). Demo files are
  ignored and never sent externally. No real backend service was contacted.

## Setup, troubleshooting and responsible demonstration

Use Python 3.13.14 AMD64 and [the exact dependency lock](../requirements.lock).
No global installs. Use a fresh writable output directory on each run. pip
check verifies dependencies, not OS permission to execute every native module.
Windows Application Control blocked sklearn.utils._isfinite in this environment.
Leave that control in place. NumPy implements training and scoring validation,
pandas writes results tables and psutil reads process memory. scikit-learn and
joblib are installed research candidates only. The model needs neither at
inference. A future scikit-learn comparison requires a permitted build.
No environment variables, physical credentials or network access are needed
after installation.

For an academic demonstration, start with the synthetic warning. Show the raw
DATA file alongside the separate schedule. Execute the README demo and inspect
the same incident across open, offline health and close messages. Contrast the
two health timelines of CSV replay and timed simulation. Display the evaluation
plot with the nuisance counts and the saturation failure case. Finish with
the physical and backend blockers. Never present a mock ACK as emergency
dispatch or a forest score as a probability of real fire.
