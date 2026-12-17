# FireGuard D04-A | 17 December 2026

## Repository and backup

The controller accepted D04-A. Before the closure commit, local `main`, cached `origin/main`, GitHub `HEAD` and GitHub `refs/heads/main` all pointed to Batch M. Both checkpoints are on both branches.

| Checkpoint | Commit | Change from parent |
|---|---|---|
| Day 3 A–L | `a610cdd63bcc8732725c06c64e94c00d46082c82` | 104 files |
| Protect Firestore write budgets and gate operational commissioning | `270ea2d72f7bcf6c73fca7d95276b36c11ef63ad` | Direct child, 29 files, +1,174 / −119 |

The original index and working tree were clean. The controller authorized only this handover and the root `.gitignore` update for closure. The document review found no private values, operator identities or hardware identifiers. No application, firmware, database or cloud changes. D04-B and D04-C remain on hold.

The initial divergence check against [origin](https://github.com/unni-krishnan-r/FireGuard.git) was 0/0. A fresh `git ls-remote --symref origin HEAD refs/heads/main` confirmed the base before committing. The closure report records the resulting commit ID and remote verification separately. Push only if the remote tip still equals the reviewed parent, without force.

## Security and recovery

Reviewed tracked paths (199 at Batch M), Day 3 changes, firmware, configuration and credential patterns across Batch M and its two parents. No credible private credential, real operator record, private radio configuration, database or backup found in scope. Test identities and synthetic captures are expected. Public Firebase web identifiers confer no server authority. The targeted review did not cover all historical commits or binary contents.

Existing exclusions cover environment files, secrets directories, credential patterns, keys, Firebase exports, SQLite, firmware LocalConfig.h and engine-generated data. Four initially uncovered probes now pass. The exact ADC filename `application_default_credentials.json` is ignored at any depth. Root-only rules cover `private.db`, its `-wal`, `-shm` and `-journal` sidecars, `backup.zip` and `operator.json`. Other names and locations may still be tracked. Keep ADC outside the repo.

Closure checks passed. `git check-ignore -v --no-index` matched all eight private probes including nested ADC. All 24 visibility probes remained visible, including five tracked fixtures, both Firebase configurations, Firestore rules and indexes. `git ls-files -ci --exclude-standard` found zero tracked conflicts. The earlier 478-test run stands. No functional change warranted a rerun.

Under detection-engine/generated, SHA-256 checks used tracked [Day 2 Batch D pins](day2-batch-d.md) and the [model pin](day1-results.md).

- releases/day02-rc1/verified ZIP `8c9262282bbbe692f640802c5bbea57ac4414c2db36ed1ebcb38e1c014a5fe2d` and manifest `fb6e80412ec3b3180390726308761f2c0e2d4221eef50bf914c09ab99d88e1ac` matched. All 73 listed members matched, with RELEASE.json as the 74th entry. All 20 dependency wheels matched the pinned manifest and SHA256SUMS. The parallel package/ ZIP and manifest differ from those pins. Internally consistent only, exclude from trusted recovery.
- lab/fit and d02a-repro forest.model.json both matched `38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`. Preserve a pinned copy for advisory ML. Local rules remain authoritative.
- D02A–D source ZIPs matched published batch hashes and 56/58/83/81 member digests respectively. DAY02-final (94) and pre10 (27) matched local inventories only. No independent pin located for those two. No restore, rebuild or off-device copy claimed. Day 2 is an earlier engine kit, insufficient for Day 3 recovery.
- Rebuild dashboard and dependencies from Git, locks and documented toolchains. Preserve reviewed benchmarks, screenshots, reports, firmware build evidence and offline kit separately for academic review. Encrypt off-device copies of private configuration, room mapping, records, exports, closed SQLite checkpoints with all sidecars, binding and authoritative project ledger. Keep credentials separately managed. Verify hashes and rehearse isolated restoration. Stop normally before snapshotting, reconcile read-only, retain event IDs and pending/dead rows, resume only matching acquisition and source time. Never reset a lost ledger to resume dispatch.

## Private off-device backup inventory

Recommended selection measured from file metadata, approximately **191.6 MiB across 583 files** before compression. Paths below are relative to `detection-engine/generated/` unless indicated. No backup was transferred or restored.

| Selection | Size | Recovery value |
|---|---:|---|
| `detection-engine/secrets/firmware-originals/` (repo-relative) | 15.6 KiB | Two original sketches, both matched documented hashes. Keep private. |
| `lab/fit/` | 111 KiB | Pinned advisory model and selection metadata |
| `releases/day02-rc1/verified/` and `wheelhouse/` beside it | 70.6 MiB | Verified Day 2 offline installation kit |
| `backups/` | 9.8 MiB | Historical source snapshots and checksums, subject to the trust limits above |
| `lab/` excluding `fit/` and `repro-venv/`, `day1-dataset/`, `day1-*.jsonl`, `verified/`, `check0*/` | 18.7 MiB | Datasets, evaluations and local run history |
| `d02*/`, `d03e-*/` and the single UUID-named run directory | 8.9 MiB | Checkpoints, run summaries and benchmark evidence |
| `d03g-final/` | 83.5 MiB | Final offline firmware build evidence, including generated configurations and logs |

The two run-history groups already include 11 SQLite files (660 KiB combined). No separately identifiable operational ledger or live room mapping was confirmed. If stored elsewhere, include those separately under the same private recovery controls. Exclude rebuildable tool caches, earlier trial builds and the unpinned parallel release package from this selection.

## Local verification

Existing Python 3.13.14, Node 24.13.0 and npm 11.6.2. No installation. Sandbox initially denied the Store interpreter and GitHub connectivity. Approved retries used the installed environment. Commands below show test invocations without output filtering. The two emulator invocations used a temporary git archive of Batch M with the original venv, temporary source on PYTHONPATH, installed node_modules, cached JDK/emulators and temporary build linked as dist. All observed emulator listeners were loopback and harness ports released.

```powershell
detection-engine/.venv/Scripts/python.exe -m pip check
npm.cmd ls --depth=0
node --experimental-strip-types --test detection-engine/tests/dashboard.test.mjs detection-engine/tests/dashboard_status.test.mjs detection-engine/tests/commissioning.test.mjs
.\node_modules\.bin\tsc.cmd --noEmit
$out=Join-Path $env:TEMP ([guid]::NewGuid())
npm.cmd run build -- --outDir "$out"
# From disposable HEAD root, $r is the original repository root
& "$r/detection-engine/.venv/Scripts/python.exe" -B detection-engine/tools/check_firebase.py --operational-rules
& "$r/detection-engine/.venv/Scripts/python.exe" -B detection-engine/tools/check_firebase.py --dashboard
# From original repository root
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
foreach ($suite in @('tests/test_commission.py','tests','tools/check_continuity.py')) {
  .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short $suite
}
```

**D04-A complete. All listed checks exited 0.** Day 3 reported 478 distinct passes. This run reproduced 478 with zero failures or skips. Python discovery passed 431 (197.34 s), continuity 16 (147.13 s), Node 16 and emulator 15 (11+2+1+1, phase deselections 2/12/12). Focused commissioning 19 (1.77 s) overlaps discovery. Operational rules, isolated Chrome outage/recovery and large history, dependencies, TypeScript and Vite passed outside that total. Vite built 2,925 modules with external output directory notice and large chunks (561.75 and 776.16 kB). No serial hardware or live Firebase checks.

## D04-B gates in order

1. Obtain owner/controller approval for the dedicated project ID, data retention, workstation custody, operators, one Gateway, one to three registered rooms/nodes, new acquisition and demo UUIDs, exact origin, recovery plan and IAM risk. No live state was inspected. No billing, provisioning, deployment, live tokens, hardware or live traffic authorized here.
2. After provisioning approval confirm [Spark](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) with no billing link and verify required APIs work without upgrade. Approve [location](https://firebase.google.com/docs/firestore/locations) before creating locked Standard Native (default), e.g. Mumbai asia-south1 or Delhi asia-south2. Neither selected. Stop on payment prompts.
3. After access approval configure verified individual Email/Password accounts, authorized domains and admin-issued [claims](https://firebase.google.com/docs/auth/admin/custom-claims) fireguard_reader=true, fireguard_stream and fireguard_session. Refresh tokens and test revocation. No operator confirmed. Register public web settings only. No hosting deployment configured. Build with matching FIREGUARD_VIEWER_JSON and FIREGUARD_VIEWER_ORIGIN for approved HTTPS or http://127.0.0.1:8443. Ordinary build disabled. Keep demo emulators separate.
4. Use separate keyless same-project sender and reporter accounts with trusted user ADC and [900-second impersonation](https://docs.cloud.google.com/iam/docs/create-short-lived-credentials-direct). Scope Token Creator to each account. Verify IAM Credentials API, metadata reads and effective roles before pilot. Both need datastore.databases.getMetadata and datastore.entities.get/create for database checks and marker read/create. Sender creates events and reads conflicts. Reporter may initialize the marker and uses unconditional set on runtime/current, requiring **both create and update** under the [Commit permission table](https://firebase.google.com/docs/firestore/security/iam). Add datastore.entities.update only to reporter. No list/delete/admin. [Server SDKs bypass client rules](https://firebase.google.com/docs/firestore/security/get-started). Reporter can alter events, and workstation can impersonate both. Require explicit acceptance or halt for redesign. Emulator success does not prove IAM.
5. Seek separate deployment approval. Save rollback policy, verify administrator and target, review deletions and deploy only firebase.operational.json rules/indexes. Wait for events sample_room, state_room and incident ascending paired with at descending, body exempt. Verify scoped reads, limit 60, cross-session denial and denied writes during authorized testing. Emulator does not certify deployed indexes.
6. Check actual [free allowances](https://firebase.google.com/docs/firestore/quotas) and prior usage. One free database, daily 50,000 reads, 20,000 writes and 20,000 deletes, 1 GiB stored, 10 GiB outbound monthly. Reset around Pacific midnight. Use one durable project ledger, 18,000 attempts including 100 reserved for markers/transitions. Three rooms for three hours estimate 16,921 before extra activity. Reads separate. Defer if usage uncertain.
7. Only with separate traffic approval follow [empty-checkpoint pilot](operational-firebase-readiness.md). Clean shell without emulator/token/file overrides, enabled plan, matching GOOGLE_CLOUD_PROJECT and FIREGUARD_COMMISSION=PROJECT_ID/LOCATION_ID/DEMO_UUID. Check metadata, marker, status, zero events, assigned viewer, expiry, denials and usage. Stop on mismatch, sign out, clear overrides, revoke temporary access and restore prior policy on failure. Serial Gateway CLI remains local-only. Later integration, physical acquisition and delivery require separate approval. Keep notifications disabled.

Official links checked 17 December 2026. Project-specific compatibility, grants, identities, quota and deployed behavior remain unverified. Academic prototype only.
