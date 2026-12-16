# FIREGUARD_DAY_3_BATCH_B_REPORT

16 December 2026 · D3-T03 · Offline design and verification complete.
Firmware audit and build blocked. C01 remains open in the existing mock.

## Baseline and results

Branch main, commit `82a552ff309d6a68728fae049f240e05eca5150d`, engine
0.2.0rc1. The 279 original cases and 18 Batch A cases remain unchanged.
No supplementary firmware tests were found. All three Batch A file hashes
matched before and after work. No production source, schema, thresholds,
ML policy, incident rules, database version or existing tests changed.

Exact commands from the repository root, executed separately in PowerShell
using the existing interpreter with approved Windows Store access

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_day3_identity.py
~~~

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

| Run | Passed | Failed | Pytest duration |
|---|---:|---:|---:|
| Initial focused tests | 18 | 0 | 0.57 s |
| Final focused tests after three additions | 21 | 0 | 0.88 s |
| Full regression including all 21 additions | 318 | 0 | 11.03 s |

All exits were 0. No pytest warnings, errors or skips were reported. The first
tool inventory encountered sandbox access denials. Approved read-only package
inspection succeeded. No new installation or change to Windows controls.

## C01 decision requested

V1 telemetry identity reuses source, provenance, room, elapsed time and
sequence across fresh sessions. No session ID distinguishes them. The mock
silently retains the first body and acknowledges a changed one. The persistent
sender already rejects a conflict while the key remains pending locally.

Approve review of a session-scoped identity, independent canonical body
comparison and durable receiver deduplication. Keep one key across retries.
Persist one receipt and business effect atomically. Return exact-key success
only after commit or on a verified identical retry. Quarantine conflicts
without replacing the original. Retry missing or mismatched responses,
storage failures and ordering gaps. Retain terminal rows for reconciliation.
Delivery, human acknowledgement and rule-based resolution remain distinct.
Do not rekey v1 rows. Require a controlled legacy drain or versioned reader
before cutover. No Member 2 agreement is assumed.

The existing Batch A observation still reproduces the flaw. Batch B tests
use a disposable SQLite reference receiver and synthetic fixtures. They cover
stable keys and distinct sessions, wrap and reboot coordinates, conflict
retention, retries across sender and receiver restart, wrong ACK, statement
and commit failure, out-of-order incident actions, replay separation, the
existing v1 outbox guard and a diagnostic frame. They do not validate an
operational service, real device identity, migration or physical durability.

## Main Unit and assistance

No RoomNode or Gateway source was recovered. Request original projects and
headers, sanitized Main Unit build copy, exact board/module and FQBN, core,
library versions and build options. Installed Arduino CLI 1.5.1, ESP32 core
3.3.0 and Xtensa GCC 14.2.0 are local candidates. No project compilation
occurred, so compiler diagnostics are unavailable. The 40-byte packet, SDK
compatibility, peer/channel behavior and sensor conventions remain unverified.

The proposed isolated diagnostic uses ten bounded FGDIAG1 synthetic frames.
Require separate approval, a non-overwriting target and qualified clearance.
Verify run, order, cadence and zero operational readings or alerts offline.
Hardware and PCB work remain on hold. No port, upload or notification was used.

## New files and next task

- [This report](day3-batch-b.md)
- [Identity, migration and ACK design](day3-identity-review.md)
- [Member 2 review handover](day3-member-2.md)
- [Toolchain evidence and standalone Gateway procedure](day3-main-unit.md)
- [Synthetic acceptance vectors](../tests/fixtures/day3_identity.json)
- [Test-only receiver and 21 cases](../tests/test_day3_identity.py)

Six new untracked files. No staged or tracked changes, commit or push.
Next proposed task is joint approval of canonical encoding and conflict
handling, then a narrowly scoped mock correction using the original 4095/320
pair. Require exact retries to succeed, conflicts to receive terminal negatives,
first content to survive and the sender to retain the conflicting dead row.
Update the old defect assertion only with approval. Keep v1 identities and
checkpoint bytes unchanged during that task.
