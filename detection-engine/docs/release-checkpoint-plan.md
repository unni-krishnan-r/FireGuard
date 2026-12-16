# D3-T17 | Proposed release checkpoint

**Pending controller authorization.** Branch `main`, HEAD `be00629798043190222220ef0034cf659b8f257e`. Base commit message `Day 3 part 1`. All paths below are relative to the repository root. The manifest covers the accumulated working tree through Batch L. The index is unchanged.

Proposed commit subject

```text
Checkpoint Day 3 offline continuity, session-bound Firebase demos and dashboard recovery
```

Proposed body

```text
Preserve existing event identities and detection policy.
Include v2 continuity, read-only reconciliation, approved firmware sources,
emulator-only status and delivery, bounded React queries, tests and evidence.
Keep private provisioning files and generated local state outside Git.
```

## Review of the large diff

There are 12 modified tracked files and 92 untracked paths with directories expanded. The tracked diff contains 11,620 additions and 1,822 deletions, excluding all untracked work. Of these, `package-lock.json` contributes 11,119 additions and 1,744 deletions, about 95.7% of changed lines. The rest amounts to 501 additions and 78 deletions. Git's line-ending notices were reviewed separately.

- Comparing the npm lock's packages map to HEAD found 710 added entries, no removed entries and no version changes for retained entries. Six existing entries differ. The root adds Firebase 13.5.1 and firebase-tools 15.40.0. @types/node, debug, escalade, ms and undici-types have dev/peer metadata changes. The locked dependency graph is a generated reproducibility artifact intended for review with its manifest. K and L installed no packages.
- Python dependency changes are the earlier optional Firebase SDK pins and matching lock. Review those together. The remainder covers the engine, Gateway, earlier C01 contract tests, UI and exclusions. Untracked files include substantial production code, five tools, tests, emulator policy and index configuration, prior sanitized firmware and documentation. No unrelated tracked edit was identified. Leave prior work intact.
- The 12 PNGs are intentional synthetic browser evidence from K and L. Exclude all local profile data, debug logs, virtual environments, node_modules, dist, JDK, emulator downloads and exports, temporary databases, WAL/SHM, benchmark output, device configuration and private originals. Do not force-add ignored content.

## Exposure checks

`git check-ignore -v` confirmed representative root and engine credential paths, both private original sketch paths, private headers for both devices, firmware build products, local Java, venv, emulator cache, exports, logs, temporary SQLite files, generated benchmark directories and frontend output. `git ls-files -ci --exclude-standard` returned no tracked ignored files. Git reported an inaccessible existing ignored pytest cache during ignored-directory enumeration. Permissions were left unchanged.

A value-suppressing review of Git-visible text checked recognizable private keys, common access tokens, embedded URL secrets, service account fields, hardcoded credential assignments and hardware-address patterns. No candidates were found. The screenshots use fabricated test identities and synthetic room data. This limited review cannot guarantee that every arbitrary secret or historic commit is clean. Keep private registration files under ignored secrets directories. The public demo registry contains only synthetic aliases and fixture UUIDs.

## Approval procedure

1. Confirm HEAD, controller approval and the path list against fresh status. Review the previously approved firmware and locks independently. Reconfirm exclusions and inspect the screenshots.
2. Only after authorization, use the following literal allowlist. Review tracked modifications, new files and test evidence as one coherent checkpoint. Do not add directories wholesale. Stop on any path drift, unexpected binary or credential finding.
3. Review the resulting index, whitespace, file counts and tests before any separately authorized commit. Push requires its own authorization. The manifest itself does not perform a Git operation.

## Exact staging manifest

One path per line. The first 12 are tracked modifications. All others are new files.

```text
.gitignore
detection-engine/pyproject.toml
detection-engine/requirements.lock
detection-engine/src/detection_engine/delivery.py
detection-engine/src/detection_engine/gateway.py
detection-engine/src/detection_engine/runtime.py
detection-engine/tests/test_day3_contract.py
package-lock.json
package.json
src/App.tsx
src/dashboard.tsx
src/monitoring.ts
detection-engine/docs/cloud-cost-analysis.md
detection-engine/docs/cloud-security-proposal.md
detection-engine/docs/dashboard-firebase-integration.md
detection-engine/docs/dashboard-l/backlog.png
detection-engine/docs/dashboard-l/closure.png
detection-engine/docs/dashboard-l/critical.png
detection-engine/docs/dashboard-l/expired.png
detection-engine/docs/dashboard-l/large.png
detection-engine/docs/dashboard-l/latest.png
detection-engine/docs/dashboard-l/normal.png
detection-engine/docs/dashboard-l/recovered.png
detection-engine/docs/dashboard-scalability.md
detection-engine/docs/dashboard/closure.png
detection-engine/docs/dashboard/critical.png
detection-engine/docs/dashboard/normal.png
detection-engine/docs/dashboard/recovered.png
detection-engine/docs/day3-batch-c.md
detection-engine/docs/day3-batch-d.md
detection-engine/docs/day3-batch-e.md
detection-engine/docs/day3-batch-f.md
detection-engine/docs/day3-batch-g.md
detection-engine/docs/day3-batch-h.md
detection-engine/docs/day3-batch-i.md
detection-engine/docs/day3-batch-j.md
detection-engine/docs/day3-batch-k.md
detection-engine/docs/dead-event-reconciliation.md
detection-engine/docs/firebase-emulator-setup.md
detection-engine/docs/firebase-environment-readiness.md
detection-engine/docs/firebase-integration-proposal.md
detection-engine/docs/firebase-integration-testing.md
detection-engine/docs/firestore-delivery-integration.md
detection-engine/docs/firmware-build-verification.md
detection-engine/docs/firmware-compatibility-audit.md
detection-engine/docs/firmware-reliability-improvements.md
detection-engine/docs/gateway-capacity-configuration.md
detection-engine/docs/live-firebase-owner-setup.md
detection-engine/docs/local-detection-continuity-implementation.md
detection-engine/docs/local-detection-continuity.md
detection-engine/docs/managed-service-evaluation.md
detection-engine/docs/offline-capacity-verification.md
detection-engine/docs/production-continuity-verification.md
detection-engine/docs/repository-checkpoint-review.md
detection-engine/docs/room-session-registration.md
detection-engine/docs/runtime-status-contract.md
detection-engine/docs/service-first-policy.md
detection-engine/docs/session-binding.md
detection-engine/docs/sqlite-v2-migration.md
detection-engine/docs/storage-exhaustion-design.md
detection-engine/src/detection_engine/background.py
detection-engine/src/detection_engine/binding.py
detection-engine/src/detection_engine/checkpoint.py
detection-engine/src/detection_engine/firestore_emulator.py
detection-engine/src/detection_engine/outbox_v2.py
detection-engine/src/detection_engine/reconcile.py
detection-engine/src/detection_engine/runtime_status.py
detection-engine/tests/dashboard.test.mjs
detection-engine/tests/dashboard_browser.mjs
detection-engine/tests/dashboard_status.test.mjs
detection-engine/tests/firebase_checks.py
detection-engine/tests/firebase_rules.mjs
detection-engine/tests/firebase_v2_checks.py
detection-engine/tests/fixtures/firmware_serial.json
detection-engine/tests/session_rules.mjs
detection-engine/tests/test_background.py
detection-engine/tests/test_continuity_gateway.py
detection-engine/tests/test_firmware_serial.py
detection-engine/tests/test_gateway_capacity.py
detection-engine/tests/test_offline_capacity.py
detection-engine/tests/test_outbox_v2.py
detection-engine/tests/test_reconcile.py
detection-engine/tests/test_session_status.py
detection-engine/tools/check_continuity.py
detection-engine/tools/check_dashboard.py
detection-engine/tools/check_firebase.py
detection-engine/tools/continuity_prototype.py
detection-engine/tools/offline_capacity.py
firebase.json
firestore.indexes.json
firestore.rules
firmware/.gitignore
firmware/MainUnit/MainUnit.ino
firmware/Room1/Room1.ino
firmware/libraries/FireGuardCommon/library.properties
firmware/libraries/FireGuardCommon/src/FireGuardCommon.h
firmware/libraries/FireGuardCommon/src/FireGuardRadio.h
firmware/tests/host_checks.cpp
src/Emulator.tsx
src/demo-sessions.json
src/receipts.ts
src/sessionFeed.ts
detection-engine/docs/day3-batch-l.md
detection-engine/docs/release-checkpoint-plan.md
```
