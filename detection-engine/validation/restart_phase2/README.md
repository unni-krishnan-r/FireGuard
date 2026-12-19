# Reproducing the Phase 2 investigation

[Controller handover](HANDOVER.md) · [Tests and exceptions](REGRESSION.md) · [Authoritative results](results/final/) · [Evidence manifest](baseline.sha256)

## Environment and preservation

Windows 11, eight logical CPUs, Python 3.13.14 with the existing locked virtual environment, pytest, pyserial and psutil, Node 24.13.0, local npm packages, local emulator binaries and JDK, Chrome, Arduino CLI and Clang. Use an isolated workstation with the repository prerequisites already installed. No live credentials, device access, service account setup, installs, discovery or deployment commands are required. The regression wrapper uses synthetic loopback emulator state and a new Chrome profile.

The study began at `ad3e38d1271edcb1948c21ce05b73db69f27c48d`. The first 22 files match the original Phase 1 manifest. The 23 Phase 1 files were hashed at Phase 2 entry. There is no older external pin for those 23. The original JSON outcomes were independently reproduced at the clean revision before source changes. All original files remain byte-identical at closure. Copy the untracked historical packages and report alongside the source when reconstructing either lane. Preserve the original line endings. The pinned model is read-only under `detection-engine/generated/lab/fit/forest.model.json` with SHA-256 `38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.

Use separate working directories for the two revisions. The unchanged Phase 1 runner rejects a modified checkout by design. Do not reset the candidate or alter the guard. `$out` must identify the same new absolute scratch folder for the two sessions. Every published JSON or SVG path is exclusive. Assertions must remain enabled. No benchmark uses a personal database.

### A. Reproduce the original study

From the clean baseline root with all 45 original files and the independently pinned model available. Use PowerShell.

```powershell
$out = Join-Path $env:TEMP ("fg3-lab-" + [guid]::NewGuid())
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH=(Resolve-Path src).Path
foreach ($name in 'd04/restart','restart_phase1/sweep','restart_phase1/properties','restart_phase1/adversarial','restart_phase1/recovery','restart_phase1/comparison','restart_phase1/controls','restart_phase1/link','restart_phase1/figures') {
  .\.venv\Scripts\python.exe -B "validation/$name.py" "$out/reproduced"
  if ($LASTEXITCODE) { throw "$name failed" }
}
Write-Output $out
```

### B. Exercise the corrected implementation

From the candidate root with the preserved packages available. Reuse the scratch destination from A. To run only the new validation, copy the already verified `results/reproduced` folder into the fresh `$out` first.

```powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH=(Resolve-Path src).Path
$p='validation/restart_phase2'
foreach ($name in 'transport','crashes','scenarios') {
  .\.venv\Scripts\python.exe -B "$p/$name.py" "$out/final"
  if ($LASTEXITCODE) { throw "$name failed" }
}
.\.venv\Scripts\python.exe -B "$p/replay.py" "$out/proof_replay"
if ($LASTEXITCODE) { throw 'history replay failed' }
foreach ($name in 'bounds','independent','figures') {
  .\.venv\Scripts\python.exe -B "$p/$name.py" $out
  if ($LASTEXITCODE) { throw "$name failed" }
}
```

The earlier [baseline replay](results/final/replay.json) uses the same schedules without injected historical proof attempts. The retained driver includes the extra negative proof challenge. The [extended result](results/proof_replay/replay.json) matches all baseline counts and adds the rejection tally. Do not sum the arrivals across overlapping runs. Each simulated key is a public test vector. Host challenges are fresh random nonces. Published fingerprints cover incoming data and tick order. Exact counts are reproducible independently of nonce values. Timings and process memory vary.

### C. Full regression

From `detection-engine` using the same environment. The web test requires the local cached JDK and emulators under `generated/firebase`, installed Chrome, free loopback ports and the existing working Node dependencies. It uses a fresh shadow copy and temporary directory junctions to local tools. No Google or Firebase credentials are passed to the SDK. Avoid simultaneous emulator runs.

```powershell
foreach ($suite in 'continuity','web_final','python') {
  $target = if ($suite -eq 'python') { "$out/final" } else { $out }
  .\.venv\Scripts\python.exe -B "$p/regression.py" $suite $target
  if ($LASTEXITCODE) { throw "$suite failed" }
}
Set-Location ..
powershell.exe -NoProfile -File detection-engine/validation/restart_phase2/firmware.ps1
```

The firmware script accepts overrides for local library, CLI and Clang paths. It creates a unique ignored compiler directory with synthetic registration only. It never calls an upload, serial or discovery operation. [Firmware summary](results/firmware.json) was transcribed from the compiler output. The candidate is not provisioned.

## Evidence map and assumptions

| Driver | Method and evidence |
|---|---|
| [support.py](support.py) | Verify historical files and the model pin. Expose the independent embedded-byte test fixture from [test_restart.py](../../tests/test_restart.py). Record host time, CPU and high-water memory. |
| [transport.py](transport.py) | [3,600 seeds](results/final/transport.json) from 14,270,000 through 14,273,599. Four processes, 96 ticks × three rooms. First 480 schedules overlap Phase 1. The remaining 3,120 supply 912,238 new arrivals. Seed XOR `0xF300` drives separate 8% lost requests and 7% lost replies as mutually exclusive outcomes, 1.1% tag faults and 12% attempts to reuse a prior proof when available. Replies are modeled within the same tick. |
| [replay.py](replay.py) | [Production receiver and SQLite](results/proof_replay/replay.json) for 480 full Phase 1 histories. Each acquisition replaces the node's prior sample, including when its transmission was lost. Only the latest acquisition can answer. Original data loss, invalid readings and retransmits retained. No extra random proof loss in this arm. Each delayed challenge receives a valid historical MAC with a different nonce. Cold-reopen checks cover every cursor, active ID and critical body. |
| [bounds.py](bounds.py) | [Finite comparisons](results/bounds.json). Ordered alphabet of three epochs × three sequences, six positions. Independent eight-action state machine with four observations, confirm, invalid reply, expiration and receiver reopen to depth six. The abstract model resets time per action. Timing boundaries have separate tests. All single-bit radio mutations, all split positions, 100 years of sparse uptime boundaries, original 50,715 transport cases and eight reservations over four power outcomes. |
| [scenarios.py](scenarios.py) | [Engine, partition, three-room storms and paired latency](results/final/scenarios.json). Two-second original schedule and 20 ms simulated proof delay. Three-hour dense benchmark. No forced limit changes fed to the detector. |
| [crashes.py](crashes.py) | [Fault cuts and format isolation](results/final/crashes.json). Only invoke the top-level command. Disposable child databases and forced exits. Explicit replay supplies any uncommitted input. |
| [independent.py](independent.py) | [Ordinal reconstruction](results/independent.json). Uses the original trace generator and separate ordinal decision logic, without calling the FG3 gate. Compares seeded counters and all Phase 1 non-timing outputs. This is implementation-independent checking on the same workstation. |
| [regression.py](regression.py) and [firmware.ps1](firmware.ps1) | [Final Python](results/final/python.json), [continuity](results/continuity.json), [web and emulator](results/web_final.json), [build](results/firmware.json) and [failure history](REGRESSION.md). |
| [figures.py](figures.py) | Cross-check totals and write [restart](results/bursts.svg) and [freshness](results/freshness.svg) charts. |

The [Phase 1 generator](../restart_phase1/README.md) documents its distribution. Consecutive simultaneous resets, forced outages and hazards are enriched deliberately. These results describe the synthetic population only. The opaque challenge protocol checks causality in software. A simulated node's latest-only response is a model assumption awaiting board verification.
