# Offline engineering reference

**Synthetic and unvalidated.** This is an experiment using scripted signals,
not physical sensor calibration, a life-safety alarm or a backend contract.
NORMAL never certifies safety. The rules are configuration hypotheses. No
accuracy, sensitivity or response time on physical fires can be inferred.

## Execution path

1. `scenarios.Plan` defines room assignments and the virtual clock.
   `samples` yields independent truth and firmware-compatible text.
2. `pipeline.replay` sends only delivered bytes through the existing
   `stream.decode` framer and contract. Withheld samples generate clock ticks,
   never sensor inputs. The detector receives no truth label or target severity.
3. `Monitor.observe` guards time and sequence before mutating room state.
   `Window` computes trailing features, `fuse` evaluates them against the
   **previous** reference, and `RoomState` decides lifecycle and health.
   Only then can `Baseline.update` admit a sample.
4. Each processed observation returns a typed `Snapshot`. The event writer
   emits only `Transition` changes. A separate `Monitor.tick` handles silence.

The [README](../README.md) has commands for generation, individual scenarios,
multi-room runs, legacy ingestion, stress and tests. No additional packages
are required.

## Dataset and ground truth

The CLI accepts one scenario per room. Without room names it assigns
B1-F1-R101 onward. Defaults are seed 42, 360 ticks, interval 2 s, jitter 0,
strength 1, event ticks [36, 78), synthetic falling optical response.
For each tick, virtual acquisition seconds are tick times interval plus
shared uniform positive jitter up to the configured jitter, which must be less
than the interval. Random draws use separate seeded streams per room and
for timing. Sensor noise is independent of the rules. A room's scenario ID
combines a plan digest and room ID. Changing the plan changes the run ID.

| Name | Scripted stimulus during the scheduled interval |
|---|---|
| normal | Post-warm-up reference jitter throughout, no event |
| drift | Gradual temperature and raw gas drift |
| cooking | Modest temperature step with gas interference |
| steam | Humidity rise with a small temperature change |
| gas | Raw MQ-2 ramp only |
| optical | Raw KY-026 step only, direction determined by the simulation |
| temperature | Temperature ramp only |
| fire | Concurrent synthetic temperature, gas and optical changes with lower humidity |
| warmup | Gas -1 during [0, 600) virtual seconds regardless of the event ticks |
| unavailable | Paired DHT NaN and both analog sentinels |
| stuck | Repeated identical gas counts |
| noise | Increased random variation on three channels |
| saturation | Analog rails, gas 4095 and optical 0 |
| loss | No delivery until the event ends, sequence continues |
| fire_outage | Fire-like script with delivery suppressed from 55% of the interval to its end |

Labels describe the scripted condition, never a detector outcome. Non-event
ticks return to normal generator inputs, including after loss. Short runs may
end before recovery. `strength` scales environmental perturbations, not faults.
Outputs are limited to the firmware's representable domains. Only warmup starts
at sequence 1. Others start at 301. These are synthetic sequence conventions.

### Artifact layout

| Artifact | Content |
|---|---|
| gateway.csv | Delivered ASCII DATA records only, seven fields, LF, no header |
| samples.csv | Header and one row per scheduled acquisition, including withheld rows |
| samples.jsonl | Same schedule as CSV, one JSON object per line |
| manifest.json | Provenance, run ID, full Plan, scheduled/delivered counts, lengths and SHA-256 digests for the three files |

Each schedule row contains `scenario_id`, assigned `scenario`, `room`, `seed`,
zero-based `tick`, virtual `acquisition_s`, inclusive `start_s`, exclusive
`stop_s`, active `label`, `delivered`, `raw` (including LF), and `provenance`
equal to `synthetic-unvalidated-v1`. Normal has an empty [0,0) event interval.
CSV quotes multiline raw fields. Read it with a CSV reader, not line splitting.
NaN is text inside the raw line, never a JSON numeric NaN. The raw-only file
cannot carry provenance, so retain the manifest alongside it. Keep generated
exports under ignored `generated/`. The small `tests/fixtures/scheduled.jsonl`
excerpt pins four representative frames before, during and after an outage.

## Clocks, ordering and missing data

The input clock is elapsed seconds, never an invented UTC acquisition time.
The simulation passes explicit virtual time. For future live experiments, pass
monotonic receipt seconds on a common origin, and tick all expected rooms during
silence. USB buffering, queued records and reconnects can distort arrival time.
Do not mix these clock domains. The original Gateway omits device uptime and
boot ID. UTC ingestion from the parser is separate and excluded from replay IDs.

Room state is keyed by source (including synthetic flag) and room ID. Consume
on one ordered thread. Equal or older acquisition times, duplicates, late fills
and out-of-order sequence values do not enter feature or reference histories.
The existing tracker may reconcile remembered holes. Unsigned rollover is
continuous. Gaps, possible restarts and returns after stale intervals break
feature windows and persistence runs. A possible restart also resets the
baseline. Silence alone retains references. Sequence restart remains ambiguous
when an old packet resembles a restart or a reboot repeats recent counters.

Recognized unavailable values remain None with quality UNAVAILABLE. A malformed
row or invalid identity cannot be attributed to a room. Continue ticking if no
usable frames arrive. For an invalid-domain measurement record with usable
identity and forward sequence, the monitor marks health DEGRADED and breaks
temporal runs. It evaluates an isolated current snapshot so a valid sibling
critical observation remains visible. It does not advance accepted sequence
history, learn, clear an incident or accumulate weak persistence from that
row. Communications health measures receipt, not correctness.

## Feature and reference settings

The executable configuration is [settings.py](../src/detection_engine/settings.py).
Use a new immutable Settings instance for a variant, set a distinct version
for changed rules, and retain that configuration with results. Example in Python:

```python
from detection_engine.monitor import Monitor
from detection_engine.settings import Polarity, Settings

cfg = Settings(version="synthetic-comparison-2", polarity=Polarity.RISING,
               window_s=30, min_samples=6, persistence=4)
monitor = Monitor(cfg)
```

| Setting | Default | Meaning |
|---|---:|---|
| capacity | 128 | Maximum source-room keys. Overflow raises instead of discarding active alerts |
| window_s / window_count | 20 / 32 | Trailing inclusive horizon in seconds and maximum points per channel |
| min_samples | 4 | Minimum points before computing continuous statistics |
| stuck_count | 10 | Consecutive identical numeric samples indicate possible sticking |
| stale_s / offline_s | 6 / 14 | Elapsed seconds with no fresh reading, inclusive |
| learn_count / baseline_count | 16 / 60 | Required clean rows and rolling reference capacity |
| update_s | 2 | Minimum time between accepted reference updates |
| noise_floor | 0.5 / 1 / 20 / 35 | Minimum scales in °C, RH points, gas ADC, optical ADC |
| learn_bands | 10–35 / 10–80 / 10–580 / 1400–2400 | Synthetic admission bands in the same channel order |
| reject_z | 6 | Reject absolute deviations at or above this robust scale multiplier |
| deviation_z / release_z | 8 / 4 | Directional deviation entry and lower hold boundary |
| persistence / recovery | 3 / 4 | Consecutive observations needed for weak support and clean recovery |
| corroboration | 2 | Distinct sustained primary sensors for WARNING |
| humid_context | 85 | Humidity context in % RH, no veto and no positive vote |

For each channel keep the current Measurement and retained count. Age is
elapsed seconds since the last numeric reading, or unknown if never observed.
Channel staleness starts at the first observation when no value has been seen.
Missing or rail samples break the channel window. ADC 0 and 4095 remain numeric
and carry saturation flags. Exact repeats can also occur from rounding and
therefore indicate suspicion only. A sensor is usable for weak rules if valid,
fresh, unstuck and unsaturated. No interpolation or zero fill is used.

Features use the retained sample mean, median, population standard deviation,
minimum and maximum. Trend is the least-squares slope against elapsed seconds.
Rate is the last two samples' difference divided by their actual time separation.
Change is last minus first. These are sample-weighted summaries, not uniformly
resampled or duration-weighted estimates. Missing statistics remain None.

Each reference uses the median and max(noise floor, 1.4826 × median absolute
deviation) per sensor over admitted rows. Provisional statistics guard updates
even before readiness. All channels must be usable and within the learning
bands. Reject any outlier, interruption, rule evidence (including candidate,
hold, context and opposing evidence), active incident or recovery row.
Updates become available to decisions on the next observation. Reset via
Baseline.reset() or a possible restart. An atypical first row or sustained
drift can stall learning. No automatic relaxation or trust in a new site
is implied. A stuck fault cannot be recognized before its repeat criterion.

## Experimental rules and fusion

All figures below are software experiment settings, not installed sensor
limits. Gas remains **raw MQ-2 ADC counts**, never ppm. The KY-026 polarity of
the installed device is **unverified**. Settings defaults to UNKNOWN and
disables optical voting. Synthetic runs explicitly supply the direction they
generate. Falling rules use negated coordinates internally. Observed values
and comparisons in emitted evidence use the original direction.

| Sensor | Support | Hold until released | Trend per second | Minimum change | Immediate critical |
|---|---:|---:|---:|---:|---:|
| Temperature °C | ≥43 | >38 | ≥0.35 | 5 | ≥60 |
| Gas ADC | ≥800 | >600 | ≥22 | 220 | ≥2100 |
| Optical ADC falling | ≤1250 | <1550 | ≤−15 | 260 downward | none |
| Optical ADC rising | ≥2550 | >2250 | ≥15 | 260 upward | none |

- ABS uses the support boundary. TREND needs both signed slope and minimum
  net change. DEVIATION requires a ready baseline, directional z at least
  deviation_z and minimum raw change. DEVIATION_HOLD uses strict comparisons
  against release_z and minimum change scaled by release_z/deviation_z.
- A large change in the opposite direction with the same magnitude criteria
  is conflicting context when other positive evidence exists. HUM.HIGH is
  supporting context only. Neither can subtract or veto critical evidence.
- Any valid current critical value fires immediately, including during learning
  or with missing siblings. A valid rail observation may therefore produce
  CRITICAL and DEGRADED together. Invalid values never vote. Several rules on
  one sensor count once. There are no probabilities or weighted confidence scores.
- Persistence is per contributing sensor across consecutive observations.
  WATCH needs one sustained sensor, WARNING needs corroboration, CRITICAL
  bypasses persistence. Peak severity is held for the incident. Recovery
  requires consecutive full-quality observations eligible for learning,
  a configured optical policy, no interruption, no positive or hold evidence.
  The learning bands and outlier guard can be stricter than the hold boundaries.
  An incident during startup can close into UNKNOWN pending learning.

## State and event semantics

Severity and health are separate. UNKNOWN covers startup, insufficient or
suspect evidence, pending persistence, silence and recovery without an active
event. NORMAL means the synthetic reference is ready and no alert or hold
applies on an eligible reading. It is not a safety judgment.

Health is STARTUP during learning, HEALTHY for complete qualified input,
DEGRADED for missing, invalid, stuck, saturated or unconfigured optical
input, STALE or OFFLINE on silence, and RECOVERING on the first complete
reading after an interruption. Degraded takes precedence on receipt. Clock
ticks do not fabricate readings or silently clear active incidents.

Transitions carry deterministic transition and incident identifiers, action,
source, room, elapsed time, optional sequence, previous/current severity and
health, reason codes, contributors, evidence (sensor, rule ID, role, observed
value, boundary and comparison), configuration version and readiness.
State changes without incidents use state or health. open, escalate and close
share the incident ID. The closing snapshot itself has no active incident.
A continuing alert with a health change emits health, not a duplicate open.
Only transitions are exported. Identifiers are replay keys, not authenticated
identities. No durable storage, external notifications or backend guarantees
are provided.

## Verification limits and decisions

The standard library supports these small windows and deterministic generators.
No numerical or ML dependency was added. Benchmark output times generation,
parsing and monitoring with perf_counter. Event writing is included only when
requested. records_per_s uses processed delivery volume over elapsed seconds.
The final monitor estimate sums reachable unique Python object sizes including
bounded histories. It excludes global/interpreter state and is neither peak
memory nor process RSS. Severity and health counts cover delivered snapshots,
while transition totals include silence ticks.

Cooking, optical interference, noise and saturation can trigger alerts in
this synthetic design. Validate physical sensor response, electrical integrity,
MQ-2 conditioning, KY-026 polarity, live timestamps, packet loss, board and
channel compatibility, reset behavior and independent local warning separately.
Recorded and independently labeled sessions, error analysis and cross-member
contracts are outstanding. No ML training, deployment or physical tests belong
to this implementation.
