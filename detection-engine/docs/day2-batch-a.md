# Day 02 Batch A | Detection engine | 2026-12-15

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

## A. Executive summary

190 tests passed, up from 162. The original model reproduced byte for byte.
Changes reject invalid training data, ambiguous models and impossible inference
inputs. The selected model, rule thresholds and hybrid policy remain unchanged.

## B. Initial state

D:\rep\FireGuard on main, remote origin, HEAD
`1d66441a005dd34ddea26800afffbd2b14c199d5`. Clean initial git status --short.
Read-only inventory used git rev-parse --show-toplevel HEAD, git branch
--show-current, git remote and git ls-files. The 43 tracked engine files
comprised 21 source files, eight test/fixture files, ten docs, README,
.gitignore, pyproject.toml and requirements.lock. Local lab artifacts were ignored.

## C. Preservation before implementation edits

Relative to detection-engine, the local backup directory is
`generated/backups/D02A-20261215-154505/`. Its source.zip SHA-256 is
`3698ddc62dfbbe674733eb169b1e16bf422dffc872e9c0f752b3d09c5ffdb5d3`.
SHA256SUMS lists 56 engine-relative member hashes plus the archive hash.
A Python zipfile script archived the 43 tracked files and all 13 files from
generated/lab/{fit,corpus,verified-eval}, including the original forest,
selection, metadata, partition files, manifest and evaluation outputs.
The allowlist excluded environments, caches, credentials and live databases.

Exact member list and CRC checks passed. Extraction into a fresh
TemporaryDirectory matched all 56 source digests. The restored model loaded
with the README pin and scored its fill vector at 0.000741586737773117.
For recovery verify source.zip against the above hash, extract into an empty
directory and compare each relative file against SHA256SUMS. The archive entry
refers to the zip beside the manifest. This is a local backup on the same drive.

## D. Baseline

Project .venv Python 3.13.14. Before source changes, pip check reported no broken
requirements and pytest -q passed 162 in 4.84 s. No pre-existing suite failures.
The initial restored-model check passed before the optional sklearn import failed.

## E. Forest audit

research.fit_forest uses one seeded NumPy generator, n independent uniform
indices per tree with replacement, then floor(sqrt(p)) distinct columns per
eligible node. Up to 64 midpoint candidates come from distinct training
quantiles at j/64. This is approximate histogram CART. With n rows, P positives,
L left rows and H left positives, Gini is 2p(1-p). Subtracting weighted child
impurities from the parent and multiplying by n/2 gives
`(nH-LP)^2 / (n L (n-L))`. The omitted factor is common for comparisons.
Importance adds sample-weighted reductions and normalizes across features.

Only positive gain splits. Exact ties keep the earliest cut then first sampled
feature. Nodes stop at the depth budget, purity, fewer than 12 samples or no
eligible cut. Each child needs six observations. Leaves store the bootstrap
positive fraction. Both scorers send equality left and average tree probabilities.
Two consecutive eligible scores at or above cutoff establish ML review.
Interruptions reset the prior streak. Hybrid review requires rule review or
supported ML review. No defect was found in this decision logic.

## F. Independent fixtures

- With fixed draws on 0..64, labels 0 x 7, 1 x 13, 0 x 45, direct class-frequency
  Gini enumeration over legal boundaries minimizes cost at 20. Cut 19.5 gives
  leaves 13/20 and 0 at depth one. Depth two splits the left child at 6.5.
- Symmetric 20/25/20 blocks tie at 19.5 and 44.5. Reversed feature draws select
  column 3 first. Constant sampled columns demonstrate excluded columns stay out.
- Sizes 5+6 and 5+8 stop, 6+6 splits, and 20 pure rows remain a leaf.
  Seed 72 replacement draws independently reconstruct four small leaf fractions.
- A split at 2 with leaves .2/.8 and constant .4 yields .3 at 2 and .6 at 3.
  Checks cover below-cutoff, equality, interruption, extreme and adjacent floats.

## G. Confirmed defects and severity

Severity reflects experimental data integrity and reliability risk.

| Severity | Reproduction before fixes | Consequence |
|---|---|---|
| High | Training labels 2 and 1 produced a leaf of 2.0 | Invalid probabilities |
| Medium | NaN training accepted, batch NaN routed right, all-infinity portable row scored 0.7541248955722639 | Invalid input could receive advice |
| Medium | Count zero returned an empty ensemble, negative depth and repeated or negative columns accepted | Invalid experiments |
| Medium | Values 1e308 and 1.7e308 overflowed midpoint addition and returned a single leaf | Lost split |
| Medium | Matching hash with duplicate threshold keys passed parsing, training provenance fields were unused by loader | Ambiguous or incomplete artifact |
| Medium | Repeated seed with distinct room and run passed extraction | Independence check incomplete |

With the first set of new tests against original code, 13 failed and 52 passed
in the two focused modules. These were new regression probes, separate from
the original suite. Additional preventive checks cover adjacent-float rounding,
large denominator arithmetic and portable export bounds.

## H. Implemented corrections and compatibility

Training checks finite matrices, aligned binary labels, configuration, distinct
columns and tree size. Extreme columns are scaled for quantile arithmetic.
An upward-rounded midpoint falls back to its lower endpoint. Gain denominators
use floating point to avoid integer product overflow. Offline prediction expects
imputed finite rows. Portable scoring accepts NaN as the deliberate missing
sentinel, rejects booleans and infinities and retains strict schema length.

Pinned JSON now rejects duplicate keys, non-finite constants and overflowed
numbers. The loader checks exported training metadata, synthetic notice,
implementation, versions, digest formats, importance ranges, selected count,
depth and cutoff. Stripped-down JSON lacking required metadata now falls back
to rules. Existing bounds remain 8,000,000 bytes, 128 trees, 4,095 nodes per
tree and depth 16. Forward-only unique children and reachability checks reject
cycles, shared children and orphan nodes. Tests mutate a real fixture and
recompute the pin so schema validation is exercised independently of integrity.
The trusted pin must still come from an independent source. No pickle is used.

## I. Files

Modified src/detection_engine/advisory.py, src/detection_engine/research.py
and tests/test_release.py. Added tests/test_forest.py and docs/day2-batch-a.md.
Ignored outputs include the backup, generated/d02a-repro and generated/d02a-demo.

## J. Dataset and features

A read-only Python scan using corpus.read_runs verified manifest partition
hashes, synthetic notices and 720 unique values each for run, room and seed.

| Partition | Runs | Delivered |
|---|---:|---:|
| Train | 450 | 64,972 |
| Validation | 120 | 17,263 |
| Historical test | 150 | 21,402 |
| Total | 720 | 103,637 |

Generation assigns partitions before windows. Extraction now checks seeds within
each split alongside room and run. Training checks cross-split overlap and
evaluation checks historical separation. Each run has a fresh monitor. Channel
windows consume current and previous delivered readings only. Missing readings
clear channel history. Each of four sensors contributes value, missing, stuck,
rail, mean, dispersion, trend and change. Targets are kept separately.

New checks flip validation labels without changing features, compare streaming
and offline vectors including NaNs, verify training medians and reproduce the
same model without a test file. These use temporary synthetic data with design
seed 46, repetitions (2,1,2), 80 cycles. Existing checks cover future changes,
deterministic generation and interrupted streams. The historical test file was
only inventoried and integrity checked. No historical test tuning or rescoring.

## K. Artifact

The README pin and independently reproduced SHA-256 are
`38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.
Corpus seed 731, training seed 104, 32 trees, depth limit 9, minimum leaf 6,
32 features and cutoff 0.25. Reproduction used existing train/validation choices
and checked validation scorer agreement to absolute tolerance 1e-12.
No replacement was necessary. The original model and corpus hashes still match
the pre-edit manifest.

## L. Safety regression evidence

Critical rule evidence persisted with zero, throwing, NaN, infinity, boolean
and out-of-range predictors. Invalid predictions disabled advice. Follow-on
silence retained the active critical incident. Missing sensor sequences kept
degraded health and the active incident without ML scores. Missing, untrusted
and malformed model files triggered rule fallback. Incident state remains owned
by the monitor. The demo and corpus identify synthetic data. These offline
checks provide no certification or evidence of real-world detection accuracy.

## M. Executed verification

PowerShell from detection-engine. Output directories below were fresh.
Use new paths for subsequent runs.

```powershell
$p='.venv\Scripts\python.exe'
& $p -V
& $p -m pip check
& $p -m pytest -q
& $p -m pytest -q tests/test_forest.py tests/test_release.py --tb=no
& $p -m pytest -q tests/test_forest.py tests/test_release.py --tb=short
& $p -m detection_engine train --data generated/lab/corpus --out generated/d02a-repro
Get-FileHash generated/d02a-repro/forest.model.json
$pin='38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
$model='generated/lab/fit/forest.model.json'
& $p -m detection_engine demo --model $model --sha256 $pin --out generated/d02a-demo
& $p -m pip check
& $p -m pytest -q -k TEL-F
& $p -m pytest -q -k 'untrusted_and_missing or bad_prediction_then_silence or model_failure_never_suppresses'
& $p -m pytest -q
```

Focused rerun passed 65 before the final adjacent-float case was added.
Final dependency check found no broken requirements. All 22 telemetry fixtures
and seven focused fallback cases passed. Final full run passed 190 in 4.87 s.
Demo used hybrid mode across three rooms, 450 inputs, 432 processed and 432
inferences, zero inference failures, 27 review snapshots, one each open,
escalate and close, 28 mock acknowledgements, zero pending and zero dead.

## N. Errors and resolutions

Sandbox access to the Windows Store interpreter failed. Approved execution
used the same project environment. Windows Application Control blocked
sklearn.tree import at _cyutility. No bypass attempted. Independent fixtures
provided the mathematical reference. Section G records the regression failures
resolved by this batch.

## O. Limitations

No sklearn comparison was possible. Distinct identifiers and reproducible
synthetic streams do not establish statistical independence in field conditions.
Hashes establish byte identity relative to the trusted pin. They cannot verify
the truth of training metadata. The backup is ignored by Git and local only.

## P. Git status

HEAD unchanged on main. git diff --cached --name-only empty. git status --short
showed three modified and two untracked files as listed in I. git diff --check
passed with Windows line-ending warnings. No staging, commits, branch changes,
history operations or edits outside the engine.

## Q. Proposed next inputs

Use a separately seeded development corpus for new robustness experiments,
an approved reference-library environment for independent CART comparison
and an independently retained backup copy. Keep historical test evidence frozen.
