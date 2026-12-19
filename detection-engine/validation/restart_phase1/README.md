# Reproduce the restart investigation

[Controller handover](HANDOVER.md) · [Implementation proposal and regression gates](DESIGN.md) · [Evidence](results/)

Run only as a synthetic lab on FireGuard `ad3e38d1271edcb1948c21ce05b73db69f27c48d`. Copy this folder together with the preserved D04 validation package and report if using a fresh checkout. Match [baseline.sha256](baseline.sha256) byte for byte, including line endings. No installation, serial devices, cloud accounts or emulator are needed. This study used the existing Windows Python 3.13.14 virtual environment, psutil, pyserial (imported by Runtime), pytest and the read-only `detection-engine/generated/lab/fit/forest.model.json` verified against the independent Day 1 pin. Do not use an adjacent digest to establish trust.

## Commands

From the repo root in a disposable PowerShell session. The recorded run passed `validation/restart_phase1/results` as the destination. The following uses a new temporary destination to preserve the published results. Every JSON/SVG write uses exclusive creation. `lab.verify` checks HEAD, rejects tracked changes and checks all 22 original files. Run with assertions enabled, never with `-O` or `PYTHONOPTIMIZE`. Scripts print elapsed CPU/wall times or the figure verification result.

```powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH=(Resolve-Path src).Path
$out=Join-Path $env:TEMP ("fg-epoch-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe -B validation/d04/restart.py "$out"
if ($LASTEXITCODE) { throw 'original sweep failed' }
foreach ($name in 'sweep','properties','adversarial','recovery','comparison','controls','link','figures') {
  .\.venv\Scripts\python.exe -B "validation/restart_phase1/$name.py" "$out"
  if ($LASTEXITCODE) { throw "$name failed" }
}
Get-ChildItem -LiteralPath $out
```

The original `restart.py` runs unchanged with new output. `controls.py` internally executes the following in `detection-engine`.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short tests/test_monitor.py tests/test_firmware_serial.py tests/test_day3_identity.py tests/test_day3_contract.py tests/test_stream.py::test_framer_bounded
```

## Evidence map

| File in this folder | Purpose | Machine-readable output |
|---|---|---|
| `baseline.sha256` | Initial SHA-256 of 21 original package files plus the prior report, paths from repository root | [Manifest](baseline.sha256) |
| `lab.py` | Shared checks, test protocol, admission policies, ordered tracker and private transactional SQLite subclass | None |
| Original `../d04/restart.py` | Repeat prior 130-position sweep including five durable checks | [restart.json](results/restart.json) |
| `sweep.py` | Dual engine comparisons, dropped first frame, transport grid | [sweep.json](results/sweep.json) |
| `properties.py` | Generative and exhaustive tests using independent acquisition ordinals | [properties.json](results/properties.json) |
| `adversarial.py` | Protocol, clocks, incidents, eligibility, wrap, allocation and no-reset equivalence | [adversarial.json](results/adversarial.json) |
| `recovery.py` | Checkpoint crashes, scope, corruption, retries, isolation and reopen | [recovery.json](results/recovery.json) |
| `comparison.py` | Anonymous boot IDs, counter blocks, modeled handshake loss, legacy ambiguity and envelope identity | [comparison.json](results/comparison.json) |
| `controls.py` | Existing offline controls including Day 3 design vectors | [controls.json](results/controls.json) |
| `link.py` | Memory-only byte source, reconnects, partial lines and candidate codec | [link.json](results/link.json) |
| `figures.py` | Aggregate checks and XML-validated charts | [burst.svg](results/burst.svg), [tradeoffs.svg](results/tradeoffs.svg) |

The manifest, nine Python files, three Markdown files and ten result files are the complete retained phase package. There are no raw traces or operational database copies. `recovery.py` uses one synthetic child at a time. Only those children terminate deliberately (81, 82, 83). Do not invoke the internal `--child` path manually. Temporary SQLite, WAL and receipt files live under fresh temporary directories. `lab.py` selects the experimental store only in the isolated Python process during construction, without patching source files. Its experimental schema number 904 makes stock readers refuse the test database.

## Experimental design

- The D04 formula supplies bounded nominal readings every 2 s, MQ-2 unavailable, and 66 °C for ten new sequence positions. A 20 s silence with regular ticks is followed by the first new sample 2 s later. Compare full results excluding environment and timing. Repeat with frame 1 missing. All three policies use real engine snapshots. Grant success is assumed before the first received frame in the lease arm. Measurements are synthetic. They establish software behavior only.
- Transport grid uses 1–1,024, 4,096, 65,535, 1,000,000, four half-range boundary values and three near-wrap heads plus `2^32−100` as specified in `sweep.py`. Histories are initialized to the exact last 65 contiguous values or the shorter prefix. The count is **1,035** heads × seven loss prefixes × seven pulse lengths. The grid uses the production tracker or the admission function alone. It does not execute 50,715 full engine trials. Nested durations share prefixes, so the results are not independent statistical trials.
- Random trials use Python Random seeds 14,270,000 through 14,270,479. A trial contains three rooms × 96 acquisition ticks. All start together and rotate generations on ticks 32, 33 and 72 with additional independent 4.5% resets on other ticks. Loss is forced on ticks 50–54 and otherwise occurs with probability .10. Surviving frames have .18 probability of 1–14 ticks extra delay and .19 probability of a second send delayed by 0–20 ticks. Each arrival uses a deterministic sub-tick offset. High temperatures are enriched near boot. Invalid humidity, paired missing DHT and unavailable MQ-2 are included. The phase does not estimate natural prevalence.
- The ordered oracle uses the hidden largest acquisition ordinal seen in that room. The lease oracle additionally knows the true active generation at delivery via an immediate, reliable control plane. No such oracle is available in the deployed product. Zero mismatches against different oracles does not establish equal freshness. The separately modeled challenge study draws independent two-leg outcomes at each tick with RNG seed 4,187 and no buffer.
- All finite sequences of length six over five ordered sample identities are checked against a maximum-set oracle. Separately, every permutation of two packets from each of three generations tests the anonymous-ID policy. Generated assertions carry seed and packet position for the main oracle. Fixed-enumeration invariants and Python generators are used instead of installing a property-testing framework.
- The wire fingerprint hashes, in seed order, the per-trace SHA-256 digests of arrival ticks and synthetic canonical lines. Recreate the same Python environment for exact comparison. Compare counts. CPU, memory, timing quantiles and queue splits may vary by run. No timing threshold was fitted to these results.

All final top-level runs returned 0. During development an absent timing helper, an incorrect expected recovery fan-out and a mismatch between mock connection count and retry settings produced nonzero exits. The final harness defines the helper, checks all four document kinds and explicitly supplies one retry for two synthetic connections. No assertion on production safety behavior was relaxed.
