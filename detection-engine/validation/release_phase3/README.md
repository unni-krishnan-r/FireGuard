# Phase 3 offline validation package

Start with the [controller handover](HANDOVER.md), [acceptance](ACCEPTANCE.md) and [file inventory](INVENTORY.md). The [separate live plan](LIVE_COMMISSIONING_PLAN.md) is excluded from offline reproduction. No credentials, live account, private database, physical port, upload, dependency installation or cloud session is required.

## Environment

Windows 11, eight logical processors, installed Python 3.13.14 virtual environment with repository lock, Node 24.13.0, npm 11.6.2, local Firebase CLI 15.40.0, cached emulator and JDK, Chrome, Arduino CLI, ESP32 core 3.3.0, Clang and installed libraries. The package imports original synthetic fixtures and the preserved Phase 1 and 2 validators. Include untracked modules, tests and historical files. Preserve exact bytes and line endings. The existing forest artifact is required for hash verification. Do not enable Python optimization.

The recorded baseline came from the intact Phase 2 working tree at entry, before Phase 3 edits. The branch HEAD alone does not reconstruct that candidate. To repeat the baseline use a separate archived Phase 2 working tree with matching [entry hashes](entry.sha256), running the same three regression modes there with a new destination. Never reset the shared checkout or write into the historical packages.

## Offline reproduction

From the repository root in PowerShell, first verify package consistency. Use installed dependencies only. The verifier parses source and data without executing the gated live entry point.

```powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = (Resolve-Path src).Path
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$z = 'validation/release_phase3'
$p = 'validation/restart_phase2'
& $py -B "$z/verify_package.py"
if ($LASTEXITCODE) { throw 'Integrity check failed' }
$out = Join-Path (Resolve-Path generated).Path ('p3-repeat-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out | Out-Null
```

Run sequentially for consistent local resource use. The web regression needs available loopback emulator ports and an isolated browser profile. Its runner creates temporary junctions and removes them on completion. Keep the SDK profiles empty. Use only the enumerated scripts.

```powershell
foreach ($mode in 'python','continuity','web') {
    & $py -B "$p/regression.py" $mode "$out/final"
    if ($LASTEXITCODE) { throw "Failed $mode" }
}
foreach ($arm in 'bounds','crashes','scenarios','transport','replay') {
    & $py -B "$p/$arm.py" "$out/history"
    if ($LASTEXITCODE) { throw "Failed $arm" }
}
foreach ($arm in 'classify','security','boundary','duration','reliability','preflight','diagnostics','audit','figures') {
    & $py -B "$z/$arm.py" $out
    if ($LASTEXITCODE) { throw "Failed $arm" }
}
```

The new summaries use exclusive output creation. Compare verdicts, counts and identities, allowing timing, memory, paths and ephemeral challenges to vary. The hidden-restart witness intentionally succeeds as a reproduction while writing a FAIL verdict for the physical requirement. Reproduction does not convert the failed criterion to PASS. The main seven-day run uses one continuous timeline. Relative resource observations can change with concurrent work. Only the disposable test subprocesses are deliberately terminated by the cut harnesses.

From the repository root, build the two synthetic sketches separately with the installed local toolchain if available. Review the local paths and parameters in [firmware.ps1](../restart_phase2/firmware.ps1) before invocation. No hardware discovery or upload is required.

```powershell
powershell.exe -NoProfile -File detection-engine/validation/restart_phase2/firmware.ps1
```

Record exit codes, elapsed times, flash, static RAM and SHA-256 of each copied sketch and its .ino.bin before disposing of the specific newly created build tree. [Recorded build](results/firmware.json) is transcribed from compiler output. Compiler paths and synthetic fixtures can affect binary hashes.

## Reading the evidence

- [Audit](IMPLEMENTATION_AUDIT.md) and [regression](REGRESSION.md) explain the baselines and the distinct historical proof-injection arm.
- [Review](RECONCILIATION.md), [security](SECURITY_VALIDATION.md) and [duration](LONG_DURATION_VALIDATION.md) separate observed properties from models.
- [Cloud controls](FIREBASE_PREFLIGHT.md), [hardware gates](HARDWARE_ACCEPTANCE.md) and [risk register](RISK_REGISTER.md) describe authorization and rollback.
- [Results](results/) are compact JSON and SVG files. Only the test-only reviewer vectors are present in source. Never use them as real keys.
