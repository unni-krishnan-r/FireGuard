# FireGuard telemetry and offline experiments

Member 1 offline ingestion workspace for Windows AMD64 and Python 3.13.14.
No hardware, backend or frontend is needed for these commands.

**SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY**

[Measured results](docs/day1-results.md) · [Engineering reference](docs/release.md) ·
[Evaluation protocol](docs/evaluation-protocol.md) · [Member 2 proposal](docs/member-2.md)

## Quick demo with this workstation's verified artifact

```powershell
Set-Location D:\rep\FireGuard\detection-engine
$p = '.\.venv\Scripts\python.exe'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
$model = 'generated/lab/fit/forest.model.json'
$out = Join-Path 'generated' ([guid]::NewGuid().ToString())
& $p -m detection_engine demo --model $model --sha256 $pin --out $out
& $p -m detection_engine health --db "$out/state.sqlite"
Get-Content "$out/mock.jsonl" | ConvertFrom-Json | Where-Object kind -eq incident
```

Check that effective mode is hybrid and pending and dead are both zero.
Artifacts and environments intentionally stay out of Git. On a new checkout,
install below and build your own model with the next commands.

## Reproduce from the repository root in PowerShell

```powershell
Set-Location D:\rep\FireGuard\detection-engine
python -m venv .venv
$p = '.\.venv\Scripts\python.exe'
& $p -m pip install -r requirements.lock
& $p -m pip install --no-deps --no-build-isolation -e .
& $p -m pip check
& $p -m pytest -q
& $p -m detection_engine --seed 42 --cycles 12 --scenario mixed
```

Use a fresh environment for reproduction. On this workstation the environment
already exists, so reruns need only the interpreter variable and final three commands.
The lock pins the environment including pip, build tools and test dependencies.
The project itself is installed editable from this directory. The lock does
not pin package hashes. Runtime uses pyserial and psutil. Research uses NumPy
and pandas. Windows Application Control blocked the installed scikit-learn
extension during initial import. No executable model deserialization is used.

## Rebuild and evaluate in a fresh output directory

```powershell
$lab = Join-Path 'generated' ([guid]::NewGuid().ToString())
& $p -m detection_engine corpus --out "$lab/corpus"
& $p -m detection_engine train --data "$lab/corpus" --out "$lab/fit"
$model = "$lab/fit/forest.model.json"
# Only for output you just trained and control. Review the printed hash.
$pin = (Get-FileHash $model -Algorithm SHA256).Hash.ToLowerInvariant()
& $p -m detection_engine evaluate --data "$lab/corpus" --model $model --sha256 $pin --out "$lab/eval"
& $p -m detection_engine runtime --mode rule --scenarios normal fire_outage steam --db "$lab/rules.sqlite"
& $p -m detection_engine runtime --mode hybrid --scenarios normal fire_outage steam --model $model --sha256 $pin --db "$lab/hybrid.sqlite"
& $p -m detection_engine demo --model $model --sha256 $pin --out "$lab/demo"
& $p -m detection_engine replay --input "$lab/demo/dataset/gateway.csv" --synthetic --source lab-demo --interval 2 --optical falling --mode hybrid --model $model --sha256 $pin
& $p -m detection_engine health --db "$lab/demo/state.sqlite"
& $p -m detection_engine benchmark --cycles 700 --mode hybrid --model $model --sha256 $pin --out "$lab/routine.json"
& $p -m detection_engine benchmark --mode hybrid --model $model --sha256 $pin --out "$lab/million.json"
& $p -m pytest -q tests/test_release.py
& $p -m pytest -q -k TEL-F
```

Never derive a trust pin from a third-party download or its adjacent metadata.
Use an independently approved digest. An incompatible runtime falls back to
rules. Evaluation requires a trusted, compatible model. Health shows the
last committed health separately from the next cold start. Use a fresh DB
for a different stream session, configuration or time origin.

## Synthetic runs

```powershell
& $p -m detection_engine --scenario normal --rooms B1-F1-R101 B1-F2-R201 --cycles 5
& $p -m detection_engine --scenario restart --interval 2 --cycles 305
& $p -m detection_engine --help
& $p -m pytest -q -k TEL-F
```

The CLI never opens a serial port. The default mixed run reports 22 accepted
records (including repeats), 8 unavailable fields, 1 invalid record, 2 malformed
records, 1 disconnect and 6 continuity events beyond first/next/normal rollover.
These are parser counts, not unique samples or confirmed wireless losses.
The simulator uses synthetic post-warm-up numbers, not calibrated observations.
It cannot validate physical performance or environmental safety.

See [the internal contract](docs/contract.md) for data quality, stream behavior
and test limitations.

## Time series, rules and events (Phases 4–9)

The commands above retain the original ingestion demo. The following subcommands
exercise a separate synthetic time-series pipeline. Run them from this directory
with the same PowerShell `$p` variable. Each export requires a **new** destination.

```powershell
$out = Join-Path 'generated' ([guid]::NewGuid().ToString())
& $p -m detection_engine dataset --output "$out/dataset"
& $p -m detection_engine run --scenarios fire --output "$out/fire.jsonl"
& $p -m detection_engine run --scenarios normal fire_outage loss unavailable steam --output "$out/multi.jsonl"
Get-Content "$out/multi.jsonl" | ConvertFrom-Json | Format-Table at_s,room,action,severity,health
& $p -m detection_engine run --scenarios optical gas --rooms B1-F1-R101 B1-F2-R201 --optical rising --interval 2 --jitter 0.2 --seed 7
& $p -m detection_engine stress
& $p -m detection_engine run --help
```

The default dataset covers 15 simultaneous rooms. The default stress run schedules
105,000 synthetic acquisitions, with 60 deliberately withheld. To change duration,
keep `0 <= --start < --stop <= --cycles`. Use the same plan arguments for dataset
and run to generate the same raw sequence. Runtimes and receipt clocks vary.

[Offline engineering reference](docs/experiments.md) covers labels, clocks,
features, baselines, configuration, rule evidence and lifecycle semantics.
All decisions are experimental. No output establishes safety or validates real
hazard detection. These legacy commands run without the new model or mock adapter.
