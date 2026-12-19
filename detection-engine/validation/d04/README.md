# D04 advanced validation package

[Report and ranked findings](../../docs/day4-advanced-validation.md) · [Results](results/)

This is an offline experiment for **ad3e38d1271edcb1948c21ce05b73db69f27c48d**. The engine, thresholds, model, app and Firebase settings belong to that checkout. This package sits outside production source and test discovery. No calibration or physical validation is implied.

## Reproduce

Use a clean checkout at that commit with this folder copied in. Use the existing Windows environment described in the report, the pinned Python dependencies including NumPy and psutil, the npm lock dependencies and installed Chrome. Use no cloud environment overrides. The existing local read-only inputs under `detection-engine/generated/` are required.

- `lab/fit/forest.model.json` with [the original approved hash](../../docs/day1-results.md)
- `lab/corpus/{manifest.json,train.jsonl,validation.jsonl,test.jsonl}` from the original seed 731 design. The model pins the manifest and training/validation hashes.
- `releases/day02-rc1/verified/{manifest.json,fireguard-day02-rc1.zip}` and the adjacent `wheelhouse/` for `checks.py`. Use only [the approved release](../../docs/day2-batch-d.md).

Use a new output directory for every execution. All evidence writes use exclusive creation. Do not run Python with optimizations that remove assertions. The following PowerShell commands mirror the measured invocations with a fresh output path. Run from the repository root. The recorded run used `validation/d04/results` from the engine and `detection-engine/validation/d04/results` from the root. The recorded order was simulation, bench, faults, restart, dashboard, paired, checks, figures, quota_curve. Running sequentially is fine.

```powershell
$out = Join-Path $env:TEMP ("fg-d04-" + [guid]::NewGuid())
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:OPENBLAS_NUM_THREADS = '1'
Push-Location detection-engine
try {
  $env:PYTHONPATH = (Resolve-Path src).Path
  foreach ($name in 'simulation','bench','faults','restart','paired','checks','quota_curve','figures') {
    .\.venv\Scripts\python.exe -B "validation/d04/$name.py" "$out"
    if ($LASTEXITCODE -ne 0) { throw "$name failed" }
  }
} finally {
  Pop-Location
}
node --experimental-strip-types detection-engine/validation/d04/dashboard.mjs "$out"
if ($LASTEXITCODE -ne 0) { throw 'Dashboard checks failed' }
Get-ChildItem -LiteralPath $out
```

`simulation.py` uses three worker processes. `bench.py` measures serial ownership with three interleaved streams. `faults.py` uses at most three simultaneous ledger writers, two deliberate mock service interruptions, and three disposable child processes that terminate abruptly during synthetic transactions. No real ports are opened for serial input. The dashboard test serves the ordinary compiled simulation using an ephemeral 127.0.0.1 listener, a temporary browser profile, same-origin content restrictions and a test-only timing probe. It does not navigate to Firebase routes. Temporary databases, receipt, browser profile and builds are disposable. Raw traces are not saved.

## Reading the evidence

- [simulation.json](results/simulation.json) contains row matrices, cluster intervals, scenario counts, paired perturbations, feature sensitivity, calibration and latency summaries. Use `rows_any` for the combined target and `rows_fire_only` for the original label concept. Counters are sparse. An absent count denotes zero.
- [paired.json](results/paired.json) checks interleaved against isolated replay. `watch` means a new incident at any level including direct WARNING/CRITICAL. Bands after 0–4 s are open left and closed right. `overlap_only` means an in-window positive flag with no new edge.
- [restart.json](results/restart.json) isolates early node reboot. [faults.json](results/faults.json) contains fault observations. A completed probe may identify undesirable behavior. Child exit codes 71, 72 and 73 are intentional.
- [performance.json](results/performance.json) contains four three-hour profiles and storage samples. [quota_curve.json](results/quota_curve.json) counts generated envelopes and estimates demand before budget enforcement. [dashboard.json](results/dashboard.json) contains web measurements and time-boundary probes.
- [checks.json](results/checks.json) records targeted existing suite commands, counts, dependency and release checks. [outcomes.svg](results/outcomes.svg) and [timing.svg](results/timing.svg) derive from the JSON. `figures.py` checks totals and parses the SVG markup before saving.
- For exact comparisons use `input_sha256_of_block_hashes`, family counters and decision outcomes. Timings, browser details, resource peaks, worker scheduling and lock delays are machine-dependent. No wall-clock timing is passed into the synthetic monitor.

## Generator specification

Each replicate uses the seven fixed triples in `simulation.TRIPLES`. Room order rotates across replicates. Each room lasts 112 ticks at 2 s. Intervals start at a uniformly selected tick 20–26 and last 28 ticks except repeated incidents, which last 14 ticks followed by a second interval starting 16–25 ticks after the first onset and ending at onset + 42. Truth and schedules are built before replay. No label, seed or future value is fed to the engine.

Seed = 9,400,000 + 100 × replicate + offset (zero-based replicate 0–239). Offset 0 pairs rapid with late, gap, missing, invalid, reverse, hot_shift, blackout, noisy and single. Other offsets equal 3 × zero-based group + slot + 1. Sharing reduces signal variation in matched comparisons. The 240 blocks, not individual readings, are resampled. The model was never fitted to this generator.

Baseline values are independent uniforms in 21–31 °C, 40–67% RH, 190–460 gas ADC and 1,650–2,210 optical ADC. Gaussian standard deviations are 0.28, 0.74, 19 and 32 in those units. Amplitude A is uniform 0.38–1.28. For rapid, the multiplier x ramps linearly to A in five ticks. Add 32x °C and 1,500x gas, subtract 920x optical. Temperature and humidity use one decimal place, ADCs are rounded and clipped. The contract accepts −40–80 °C, 0–100% and 0–4,095 ADC, with paired NaN or −1 indicating unavailable. Deliberately invalid values are separately identified. These ranges describe a software exercise. ADC counts have no physical concentration interpretation.

| Family | Scheduled alteration |
|---|---|
| Rapid, gradual, weak | Reference, 28-tick ramp, or 28% of reference amplitude |
| Gas, single | Only gas rises by 2,200A over 12 ticks, or only temperature follows the reference |
| Repeated | Two rapid ramps, separated by 2–11 quiet ticks |
| Missing, invalid | DHT and optical unavailable with gas remaining, or humidity 103% during reference |
| Late, gap, blackout | First six records arrive 18 s late before the current record at +0.01 s, first ten absent, or all interval readings absent |
| Reverse, noisy, hot_shift | Opposite optical response, fivefold background noise, or all-run offsets +12 °C, +260 gas and +340 optical |
| Normal, drift | Unchanged, or gradual +4A °C and +440A gas over the disturbance |
| Steam, cooking | +7A °C, +35 RH, −300A optical, or +8A °C, +17 RH and +650A gas |
| Transient | Two ticks of +15A °C and +740A gas |
| Gas rail, optical rail | Gas 4,095 or optical 0 for the disturbance |

The last four rows describe negative scripts for the combined benchmark. They do not imply that saturated sensors, cooking or steam are safe. Gas alone is positive for the combined target and negative for the original fire-like target. The explicit falling optical direction applies to these synthetic profiles only.
