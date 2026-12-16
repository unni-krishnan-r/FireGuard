# FireGuard | Day 3 final handover

16 December 2026 · Academic prototype · Up to three rooms · On-demand operation

## Checkpoints

The approved Day 3 A–L tree is `a610cdd63bcc8732725c06c64e94c00d46082c82` on `main`. The follow-up local commit containing this handover is titled `Protect Firestore write budgets and gate operational commissioning`. Resolve it locally with `git log -1 --format=%H -- detection-engine/docs/day3-final-handover.md`. The controller report supplies both hashes. No push was authorized.

## Present operating boundary

- The local detection engine retains rule authority, existing thresholds, advisory ML policy, serialized event identities, v1 compatibility and explicit v2 continuity. Keep dedicated acquisition checkpoints. The ordinary 10,000 and demonstration 75,000 admission settings remain. A full disk can still prevent persistence.
- The normal dashboard offers standalone simulation and a separate Firebase emulator viewer. Scoped status is sampled every 15 seconds and expires after 35. Room and incident history use bounded 60-document queries. The emulator data is synthetic. All local services must remain bound to 127.0.0.1.
- The [approved local design](day3-batch-l.md) was checked through Chrome with 21,563 emulator documents. Only the initial 202 receipts used ordinary background delivery. The remainder was an isolated accelerated fixture. Its high-churn volume exceeds a Spark day. Reruns now write captures to the temporary test workspace so reviewed Day 3 evidence stays unchanged.
- The [new write policy](firebase-quota-protection.md) limits metered attempts across sessions. Retain the ledger and keep the same project assignment. Monitor reads in the provider console separately. A paused worker can require operator review and a manual resume. Status may expire while acquisition continues.
- The [operational adapter](operational-firebase-readiness.md) is an opt-in API. There is no default live connection or automatic upload through the Gateway CLI. Operational location, real operator claims, domain authorization, token minting, IAM, indexes, network latency and quota behavior remain unverified in the cloud. Firmware and radio behavior were outside this batch.

## Operator recovery

1. For a stalled session, check free disk space, the local process and its health, then the worker pause reason and ledger usage. An expired dashboard report cannot establish local health.
2. After graceful shutdown, inspect a trusted closed snapshot using [read-only reconciliation](dead-event-reconciliation.md). Preserve the database, all sidecars and the project ledger. Never delete rows, replace event identities or bypass blocked successors.
3. Reopen only the original acquisition with matching binding, settings and continuing source time. Verify available allowance and clock before resuming. Resolve terminal conflicts with controller review. Do not assume a sequence discontinuity proves a reboot.
4. The [verification report](day3-batch-m.md) contains the local test commands. Do not mix emulator and operational environments. Avoid changing Windows execution controls. Build and emulator dependencies are already present in this workspace.

## Day 4 proposal

1. Review both local commits. Confirm the physical room mapping, project ID, region, retention, authorized operators, workstation custody and acceptable IAM scope. No secrets are needed in chat.
2. After separate provisioning approval, follow the [owner checklist](live-firebase-owner-setup.md). Review access, restore procedure and quota reserve before deploying any policy.
3. With explicit traffic approval, exercise the empty-checkpoint marker/status pilot. Check real indexes, deny cases, expiry, usage and shutdown. Halt on unexpected billing or privilege requests.
4. Seek separate hardware and event-delivery authorization before wiring a supervised acquisition to the operational API. Verify sensor provenance, retries, reconciliation and power-loss recovery. Keep external notifications disabled.
