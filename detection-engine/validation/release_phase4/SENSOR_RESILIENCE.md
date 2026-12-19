# Optical polarity, missing inputs and invalid readings

**Workstreams E and F · Offline evidence.** The authenticated path retained all 6,495 pre-existing critical incidents in the fault grid. A separate frozen optical trace exposed a release limitation. With an apparently plausible constant value, the monitor closed the incident at sequence 6 and diagnosed the frozen channel at sequence 10. This blocks any claim of reliable physical fault detection before automatic closure.

## Behavior and operator response

1. [FG3 decoding](../../src/detection_engine/proof.py) checks raw floating-point ranges before rounding. Humidity 100.01% cannot become a valid 100.0% reading. Temperature outside −40 to 80 °C and relative humidity outside 0 to 100% are invalid. NaN denotes an unavailable reading and infinities are invalid. ADC −1 is unavailable, other values outside 0–4095 are invalid, and 0 or 4095 indicate saturation. Missing or invalid channels carry no replacement value.
2. [Feature windows](../../src/detection_engine/features.py) clear affected channels. [The monitor](../../src/detection_engine/monitor.py) uses verified FG3 order even when one channel is invalid. Duplicates, late fills and old proofs supply no votes. A gap, restart or prolonged silence breaks continuity. The default stale and offline intervals are 6 and 14 seconds. The legacy invalid-record path retains its separate immediate-evidence behavior.
3. Valid siblings can sustain WATCH or WARNING despite a failed channel. The focused gap test offered temperature 47 °C, gas ADC 960 and invalid humidity on sequences 1, 2, 4, 5 and 6. WARNING appeared on 6. An independently valid temperature of at least 60 °C or gas ADC of at least 2100 retains the immediate critical override. A high gas rail can therefore raise CRITICAL while saturation blocks normal recovery. Invalid input cannot train the baseline or qualify a clear. The invalid-record test also rejects advisory eligibility.
4. Check `health()["freshness"][room]` for `sensor_faults`, `polarity`, reference state and freshness. [Health reasons](../../src/detection_engine/sensor_health.py) describe the latest verified sample. After reopening, require new verified data before treating an empty fault list as current. Preserve the original peak, incident identity, verified coordinates and fault history for review. A stale or silent device leaves coverage uncertain.

| Condition | Diagnostic and response |
| --- | --- |
| Unknown polarity | `OPTICAL_POLARITY_UNKNOWN` blocks optical support, learning and automatic recovery. Valid non-optical evidence remains available. No automatic polarity selection occurs. |
| Configured FALLING or RISING | The configured direction controls positive optical evidence. A usable opposite excursion alongside independent temperature or gas support can produce `OPTICAL_DIRECTION_CONFLICT` through the opposing absolute band or relative evidence. This blocks recovery on that frame. |
| Contradiction or suspected sensor replacement | Treat the installation as requiring review. A lone ADC reading cannot establish direction. Conflict is evaluated per frame and can disappear on subsequent nominal frames. Physical reversal under an unchanged identity can remain invisible. |
| Known direction, transient fault resolved | Require fresh, eligible, corroborated recovery. The default four qualifying observations lead to provisional recovery. A later same-generation exchange must use a challenge issued beyond the prior proof window. [The continuity guard](../../src/detection_engine/recovery.py) can resume the same incident after a close. |
| Persistent fault or unverified direction | Keep degraded coverage visible and preserve unresolved evidence. Obtain independent calibration and documented authorization for the specific installation before changing direction. Reopening the same checkpoint with a different polarity fails the context check. A supervised migration or re-enrollment must account for active incidents, prior heads, pending work and fresh reference qualification. There is no automatic handoff or override. |

The [focused regressions](../../tests/test_phase4_sensors.py) exercise both directions, isolation from a second room, refusal of an in-place polarity switch and recovery after known stuck and missing inputs. An UNKNOWN configuration retained the warning and disabled learning through receiver reopen, node restart, 100 nominal-looking observations and a later tick. Synthetic direction labels establish software behavior only.

## Fault experiments

[Harness](sensor_lab.py) · [Measurements](results/sensors.json)

The in-memory FG3 gate and monitor exercised a finite grid over temperature, humidity, gas and optical values, all three polarity settings and both initial incident states. The 12,990 histories contained 38,970 fault observations and 38,970 duplicate or historical controls. Counts with one, two, three and four affected channels were 2,940, 5,442, 3,744 and 864. The 11,712 histories with an invalid input overlap the 6,384 with an unavailable input.

| Entry condition | Histories | Observed result |
| --- | ---: | --- |
| Active critical | 6,495 | All retained original ID and peak |
| Inactive, valid absolute trigger | 2,265 | Immediate critical |
| Inactive, no absolute trigger | 4,230 | 2,724 UNKNOWN, 1,307 WATCH, 199 WARNING |

No fault-grid observation trained the baseline or produced NORMAL. Two additional seeds (4602401 and 4602402) covered 360 intermittent histories with short clean runs, gaps, boot changes and 18 s silences. They produced 7,185 held observations. All 240 known-direction histories recovered after qualification and all 120 unknown-direction histories remained held. The run used 6.33 CPU seconds over 6.67 wall seconds with a 47.6 MiB peak.

**Counterexample retained.** In both constant-optical probes, ADC stayed at 1850 for 25 samples. When temperature stayed critical through sequence 12, the stuck flag appeared at 10 and the incident stayed open. When only sequence 1 was critical and other channels then varied within nominal ranges, closure preceded the stuck flag by four observations. A plausible short freeze can look identical to a healthy steady signal. Repeated window resets can also delay diagnosis. The experiment demonstrates early closure in this trace. It cannot establish whether a physical hazard would have persisted.

Before relying on unattended physical recovery, require a separately reviewed detection or independent sensor-health mechanism and tests for freezes beginning at each recovery position, intermittent flat segments, restarts during those segments and genuine stable signals. Retain both traces as regression controls. No threshold change or physical calibration was made here.

## Matched synthetic classification

[Comparison harness](classification_lab.py) · [Phase 4 results](results/sensors_classification.json) · [D04 generator and scorer](../d04/simulation.py) · [Historical results](../d04/results/simulation.json)

The current legacy replay reproduced the historical combined-target row metrics. Both arms used the same block-input digest, pinned forest, 240 replicates, 5,040 streams and 112 scheduled ticks per stream. Of 564,480 scheduled ticks, 555,360 delivered observations included 1,440 ignored late arrivals, leaving **553,920 scored rows**. The FG3 comparison assumes instantaneous simulated proof for current deliveries and one generation. It includes no SQLite recovery, physical timing, cloud delivery or hardware effects. The arms compare the full paths. They do not isolate a causal effect for any single change.

The combined synthetic target includes fire and gas. Precision and recall refer to scored rows. FPR and FNR use actual negatives and positives respectively. The ML screen and hybrid review are advisory. The JSON also contains fire-only metrics, interval estimates and family counts.

| Scorer | Precision | Recall | FPR | FNR | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Legacy rule | 58.27% | 66.69% | 8.69% | 33.31% | 0.622 |
| FG3 rule | 57.67% | 71.93% | 9.61% | 28.07% | 0.640 |
| Legacy hybrid | 58.80% | 70.84% | 9.04% | 29.16% | 0.643 |
| FG3 hybrid | 58.17% | 76.06% | 9.95% | 23.94% | 0.659 |
| ML screen, both arms | 89.50% | 60.22% | 1.29% | 39.78% | 0.720 |

FG3 rule counts were 61,351 true positives, 45,040 false positives, 23,940 false negatives and 423,589 true negatives. Compared with legacy there were 4,468 fewer false negatives and 4,305 more false positives. This trade-off requires explicit review.

| Event metric | Legacy | FG3 |
| --- | ---: | ---: |
| Rule matches of 3,600 | 2,639 | 2,780 |
| Hybrid matches of 3,600 | 2,658 | 2,799 |
| ML screen matches of 3,600 | 2,407 | 2,407 |
| Invalid-humidity rule matches of 240 | 76 | 240 |
| Repeated-event rule matches of 480 | 441 | 418 |
| Rule nuisance starts | 539 | 569 |
| Matched rule detection p50 / p95 / p99, s | 8 / 24 / 24 | 6 / 24 / 24 |
| Observed rule clearance delay p50 / p95 / p99, s | 6 / 26 / 26 | 8 / 28 / 28 |
| Censored rule clearances | 280 | 307 |

The scorer requires a rising review edge inside the truth interval. A flag held from an earlier event can therefore leave a later event unmatched. Of 3,600 FG3 rule events, 820 had no matching new edge. Blackout matched 0 of 240 and the missing-input family matched 26 of 240. FG3 also recorded 51 guarded continuations. Detection delays omit unmatched events and clearance delays exclude censored observations. The aggregate improvement cannot support a blanket no-miss claim, a physical false-alarm estimate or unattended deployment approval.
