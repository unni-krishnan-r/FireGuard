# FireGuard detection engine | Day 02 RC1

Local version 0.2.0rc1. Windows AMD64, CPython 3.13.14. This candidate is
for **offline integration testing only**. No physical testing, live backend
or safety approval. [Physical hold points](firmware-readiness.md) remain open.

## Contents and integrity

Keep fireguard-day02-rc1.zip and its external manifest.json with the separate
wheelhouse directory. The archive includes src, a pure Python wheel, fixtures,
tests, dependencies pinned in requirements.lock, an installed-environment lock,
the original model and fit metadata, docs, offline tools and RELEASE.json.
The companion wheelhouse contains pinned third-party wheels for this platform.
Keep it local to the approved testing environment. No virtual environment,
historical datasets, device logs, SQLite files or private credentials are needed.

Verify the archive SHA-256 against an independently retained release digest
before extraction. RELEASE.json records per-file hashes and dependency hashes.
Hashes detect changes relative to a trusted reference. They are not signatures.
Do not trust a replacement manifest supplied with a changed archive.

## Offline installation

In a new working directory extracted from the trusted ZIP, set $wh to the
absolute path of the verified companion wheelhouse. Use a new Python 3.13.14
virtual environment. The example paths below are placeholders.

```powershell
$wh = 'D:\example\wheelhouse'
$meta = Get-Content -Raw RELEASE.json | ConvertFrom-Json
foreach ($file in $meta.dependencies.PSObject.Properties) {
    if ((Get-FileHash (Join-Path $wh $file.Name)).Hash -ne $file.Value) { throw 'Dependency mismatch' }
}
foreach ($file in $meta.members.PSObject.Properties) {
    if ((Get-FileHash $file.Name).Hash -ne $file.Value) { throw 'Member mismatch' }
}
python -m venv .venv
$p = '.venv\Scripts\python.exe'
& $p -m pip install --no-index --no-cache-dir --find-links $wh -r requirements-installed.lock $meta.wheel
& $p -m pip check
& $p -m pytest -q
& $p -m pytest -q -k TEL-F
$model = 'generated/lab/fit/forest.model.json'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
& $p -m detection_engine demo --model $model --sha256 $pin --out generated/rc-demo
& $p -m detection_engine record-demo --record generated/rc-session --db generated/rc.sqlite --mode hybrid --model $model --sha256 $pin --telemetry-every 1
& $p -m detection_engine session-check --session generated/rc-session
& $p -m detection_engine session-replay --session generated/rc-session --mode hybrid --model $model --sha256 $pin
```

Verify effective hybrid, original policy, zero inference failures, mock ACKs
with no pending or dead events and equivalent replay on the same profile.
For repeated demos choose fresh paths. The baseline runtime mode is rule.
The experimental persistent gate is opt-in. Missing or incompatible model
inputs fall back to rules. The pinned wheel installation excludes build-only
setuptools. Rebuilding requires the original full lock including setuptools
84.2.1 and wheel 0.48.0. The offline verifier installs a built wheel. Do not
disable application control to import optional native research modules.

## Rebuild and verify from the engine source directory

The build command expects the pinned project environment and the same
companion dependency wheels. It builds in a temporary copy with a fixed
source epoch and archive metadata. Pass a new destination. Verification
creates a separate temporary environment, uses no index and removes it
after running imports, pip check, regression tests, demo and session replay.
The verifier refuses mismatched archive or companion hashes.

```powershell
$p = '.venv\Scripts\python.exe'
$dest = 'generated/releases/rebuild-example'
$wh = 'generated/releases/day02-rc1/wheelhouse'
& $p tools/release_candidate.py build $dest $wh
# Compare to the independently recorded digest before verification.
& $p tools/release_candidate.py verify $dest $wh --sha256 $trustedArchiveDigest
```

See [Gateway acquisition and replay](gateway.md) for the explicitly selected
port example, [recovery and operational limitations](runtime-recovery.md),
[provisional handover](member-2.md) and [telemetry specification](contract.md).
Historical experiment reports describe their original workspace. Paths to
ignored historical backups and large datasets are not release dependencies.
