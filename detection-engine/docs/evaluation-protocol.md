# Frozen synthetic comparison protocol

SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY

The target is membership in the active scripted fire or fire_outage interval,
not real fire, danger or a safety classification. Other scripts, including
gas-only excursions and saturated ADC, are negative for **this target**.
Counting them as nuisance review starts does not imply those inputs are safe.

The split is fixed before feature extraction. Use 30/8/10 repetitions of
each of 15 scenarios in train/validation/test. Use the first highest validation
positive-class record F1 over two forests and four cuts. Do not refit or
tune against test. Compare against always-negative, a depth-one training
stump, and the broader rule WATCH-or-higher screen. Ablate temporal features
on validation only. Report test first-half profile families and the more
challenging half (odd repetitions) separately.

Score every delivered row including unavailable fields. A positive screen is
WARNING or CRITICAL for rules. For ML comparison only, require two consecutive
eligible scores at or above the selected cut. Require two usable primary
channels to score. For hybrid, retain every rule positive and additionally
flag a persistent ML screen with current rule support for review. This is a
separate review flag, never an actuator or a severity change. Abstention is
counted as no ML flag for confusion matrices. Report coverage. Rows without
a flag do not certify normality. Rows suppressed by transport have no record
prediction but still count in event exposure.

A review episode starts on a false-to-true edge on delivered rows, lasts to
the next delivered false row or run end and is held over silence. The first
start in a positive [start,stop) matches that event. Additional starts inside
are duplicates. No onset in the interval is a miss. Starts outside positive
intervals count as nuisance episodes. The rate denominator is total scheduled
room-hours. Latency measures first matched start minus scripted onset in
virtual seconds. Duration includes unmatched episodes, censoring at run end.
No tolerance window. Subgroups use the same rules. These review episodes are
distinct from monitor incident IDs and from repeat deliveries.
