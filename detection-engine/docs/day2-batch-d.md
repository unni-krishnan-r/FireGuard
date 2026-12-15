# FireGuard | Day 02 Batch D execution report

15 December 2026 | Member 1 | Offline integration candidate 0.2.0rc1

**Experimental. No ESP32, electrical, wireless, backend or fire-safety validation.**

[Offline installation](release-candidate.md) | [Recording guide](gateway.md) |
[Physical checklist](firmware-readiness.md) | [Member 2 handover](member-2.md)

## A. Executive summary

Implemented a single-owner serial command, read-only discovery, recorded
sessions, integrity and quality checks, paced or accelerated replay and a
hardware-independent serial demo. Both the project environment and a fresh
local offline installation passed 279 tests and all 22 telemetry fixtures.
The mock session replay matched all 48 input outcomes. The release archive
and its manifest rebuilt byte for byte. Physical work remains on hold.

## B. Starting workspace

D:\rep\FireGuard on main at `1d66441a005dd34ddea26800afffbd2b14c199d5`.
The existing A-C working tree had 11 modified and 17 untracked files in
detection-engine. Baseline in the project .venv passed 263 tests in 8.66 s.
pip check found no broken requirements. Reviewed the Day 01 and A-C reports,
contract, recovery, release and handover notes. No historical performance
benchmark, ML fitting, policy optimization or consumed holdout evaluation
was repeated.

## C. Post-C preservation

Verified the Batch C backup generated/backups/D02C-20261215-161313/source.zip
against `c3e9cd84f11a95c7815da30391fe4a0082a7b6c5f6d95f9ee4c8791c132ce8c3`.
All 83 members restored to an isolated temporary directory and matched the
recorded digests. Seven members had since changed as expected from C.

The new [post-C source ZIP](../generated/backups/D02D-20261215-162926/source.zip)
and [SHA256SUMS](../generated/backups/D02D-20261215-162926/SHA256SUMS) cover
81 members. Archive SHA-256 is
`cc5e7ec90507438fc9b9b479912f1e3cdb7093c5608a7551e9996dc65c262ccf`.
The allowlist retained source, tests, fixtures, tools, configuration, model,
fit metadata, evaluation reports and data manifests. Redundant generated
JSONL datasets, databases, environments, credentials and caches were excluded.
Exact ZIP lists, CRCs and restored member SHA-256 values passed before edits.

## D. Live serial implementation

Previously only the injected serial path existed. The CLI now calls the same
serial_chunks and serial_inputs, Framer, parser, validator and Runtime.process
as the tested pipeline. Monitor owns continuity, windows, baseline and rule
decisions. Advisor adds review only. The existing SQLite transaction still
commits the room checkpoint and outbox together. There is no second detector
or background port reader. The added raw field carries normalized line text
only for DATA frames that produced readings. Serial timeouts tick expected and
newly observed rooms. Shutdown closes the reader and runtime.

## E. Discovery and operator configuration

The ports command lists device names and optional USB identifiers, without
opening devices. Enumeration and unavailable-port rejection were verified
using mocks. No actual port was queried or opened in testing. The live command
requires an explicit enumerated device, expected room and dedicated local
database. Serial defaults are 115200 baud, one-second timeout and three finite
retries. The [operator guide](gateway.md) covers retry delay, acquisition
duration, metadata, local recording, optical profile, monitoring, model pin
and continuing time origin. Its COM value is deliberately a placeholder.

## F. Recording

The fireguard-session-1 recorder creates a new directory exclusively. It
writes the ordered observations separately from derived decisions. Retained
fields include host UTC and elapsed time, sequence, room, DATA line, per-field
value and quality, disconnects, ticks and continuity diagnostics. Raw ASCII
line terminators are normalized away. Potentially sensitive diagnostics and
unparseable lines keep classification and reason only. This is a telemetry
recording, not a byte-for-byte device console log.

## G. Metadata and provenance

[Session template](session-template.json) fields cover hardware, firmware,
sensor modules, calibration, environment and room notes. session.json adds
session ID, host start UTC, settings, source type, synthetic flag, expected
rooms, release, review policy, effective mode and loaded model identity.
summary.json records end UTC, counts and room quality. manifest.json seals
four files with SHA-256. Missing values remain null. Zero ADC is retained.
No device, Gateway hardware ID, boot, acquisition UTC or uptime is inferred.

Mock injection always sets mock_serial and synthetic true, including the
injected live-command path. The actual selected-port path declares
physical_serial. Independent simulation retains its historical synthetic
notice. Recorded replay has a new source namespace and replay notice and
preserves original provenance. These declarations do not authenticate hardware.

## H. Recording reliability

The recorder flushes each input before detection and each decision afterward.
Both files are synced and closed before publication of the completion marker.
Storage failure stops processing rather than allowing unrecorded continuation.
An exception can leave an input without a decision or a committed checkpoint
without its matching output line. The two persistence systems do not form
one transaction. An absent or invalid manifest is always incomplete.

Tests injected permission denial, unavailable transport, KeyboardInterrupt,
unexpected reader failure, input/output write errors, sync errors, existing
paths and tampering in all four sealed files. An additional disposable
subprocess exited with code 73 just after a critical observation. Only the
session header and two stream files remained. Verification rejected the
unsealed session. SQLite reopened with one active incident and four pending
envelopes. No power-loss guarantee follows from these tests.

## I. Replay

session-check verifies hashes, source flags, session IDs, timing order, paired
indices, DATA normalization and per-room counts. session-replay revalidates
the recorded DATA and advances the monitor at original elapsed times. Pacing
uses optional sleeps. Current host time and source identity remain distinct.
The default and persistent hybrid runs each matched 48/48 outcomes. The
comparison includes severity, health, active flag, transition action, reasons,
baseline readiness, model score, review flags and null outputs. It excludes
regenerated IDs and host UTC. A resumed recording cannot reconstruct preceding
checkpoint history from its own inputs alone. Existing CSV replay still uses
an assumed cadence.

## J. Monitoring

Periodic structured terminal reports show source status, recent room fields,
last valid values and times, severity, health, active status, model availability,
counts, gap events, recording state and local backlog. Set --monitor-seconds 0
to turn off periodic reporting. Port and runtime failures surface as bounded
diagnostics. Prior values, missing measurements and NORMAL never guarantee
environmental safety.

## K. Hardware-independent integration evidence

The fresh installed CLI ran record-demo with original hybrid and telemetry
sampling every admitted reading. The local mock accepted one logical copy
of each of 23 messages after one retry. No external services were used.

| Observation | Verified count |
| --- | ---: |
| Rooms / total runtime inputs including ticks | 2 / 48 |
| Accepted frames / invalid sensor records | 11 / 1 |
| Diagnostic / malformed / disconnect events | 2 / 2 / 2 |
| Duplicate ignored / gap events | 1 / 2 |
| Processed readings / inferences | 11 / 8 |
| Checkpoint commits / transitions | 14 / 9 |
| Incident opens / closes | 1 / 1 |
| OFFLINE / RECOVERING changes | 2 / 2 |
| Delivery attempts / acknowledged | 24 / 23 |
| Pending / dead / inference failures | 0 / 0 / 0 |

The fragmented CRLF frame was reconstructed. A truncated frame was rejected
at disconnect. The mock critical incident remained active during the outage
and missing return. The finite injected live command stopped before recovery
with one active incident. The longer demo closed only after fresh qualifying
data. Total inputs include heartbeats and diagnostics, not 48 sensor samples.

## L. Collection preparation

Use the [independent annotation template](annotation-template.json) separately
from predictions. Group by session and room. Preserve the original order,
source, room assignments, time uncertainty and calibration state. Count
unavailable and invalid fields separately. The demo recorded an unavailable
gas value and a distinct invalid gas value in room R102. R101 had one
duplicate and two provisional skipped positions. These are sequence
observations, not a measured radio loss rate. Reserve sessions, devices,
sites and time periods before training. No physical corpus was created.

## M. Firmware compatibility

The repository contract specifies DATA,room,seq,temp,hum,gas,flame at 115200
baud and nominal two-second acquisition. It documents a native Reading
structure expected to be 40 bytes, NaN and -1 sentinels, raw ADC values and
unsigned sequence numbers. No original firmware sketches or C++ sources
were available in this workspace. Actual build identity, ESP-NOW ABI,
peer settings and wire spelling remain unverified. See the
[prioritized firmware backlog](firmware-readiness.md) for migration boundaries.

## N. Physical blockers

Electrical clearance, the unexplained RoomNode sound, supply suitability,
ADC voltage review, baseline confirmation and supervised procedures remain
open. Keep PCB fabrication on hold. COM assignment, original capture,
single-node communication, physical disconnect/reconnect, room mapping,
multi-node tests and sensor calibration all require subsequent approval.
No device was powered, flashed or tested.

## O. Member 2 integration

The [provisional handover](member-2.md) covers telemetry, separate severity
and health, incident actions, evidence, host time, model identity, retry,
ACK and receiver idempotency. Existing examples and mock outputs retain the
proposal envelope keys. The notice enum was broadened for provenance. Older
strict consumers must review this change. Tests check required keys, notice,
IDs and mock acceptance. They are not full server contract validation. No
endpoint, authentication scheme or central schema was finalized. Live
delivery remains local in the outbox and requires supervised reconciliation.

## P. Release contents and reproducibility

Use the **verified** directory under generated/releases/day02-rc1.
The [74-member ZIP](../generated/releases/day02-rc1/verified/fireguard-day02-rc1.zip),
[external manifest](../generated/releases/day02-rc1/verified/manifest.json) and
[companion wheelhouse](../generated/releases/day02-rc1/wheelhouse/) form the
offline kit. SHA-256 of the ZIP is
`8c9262282bbbe692f640802c5bbea57ac4414c2db36ed1ebcb38e1c014a5fe2d`.
The external manifest hash is
`fb6e80412ec3b3180390726308761f2c0e2d4221eef50bf914c09ab99d88e1ac`.
The ZIP contains the engine wheel, source, fixtures, tests, model and metadata,
two dependency locks, release inventory, guides, templates and mock handover.
A separate temporary rebuild reproduced both ZIP and manifest bytes exactly.
This report and post-build verification are external to avoid recursive hashes.

## Q. Isolated release verification

The project interpreter built the pure Python wheel with pinned setuptools
84.2.1 and wheel 0.48.0. Twenty compatible pinned dependency wheels were
recovered from the existing local pip cache. Each non-directory payload
except the wheel RECORD was checked against the installed distribution
before copying. The build-only setuptools wheel was unavailable in the cache
and is not required to install the built package. The companion wheels are
for this Windows AMD64 / Python 3.13 environment.

The verifier checked the trusted archive digest, CRCs, restored hashes and
all companion digests. It created a fresh temporary venv, installed the
engine wheel and locked dependencies with --no-index --no-cache-dir, verified
the package location in the new site-packages, loaded the 32-tree forest
and ran pip check, tests, demo, recording, quality verification and replay.
No downloads were needed. The [verification record](../generated/releases/day02-rc1/verified/verification.json)
reports 279 passed in 11.16 s, 22 fixtures passed in 0.70 s, no broken
requirements and 28 mock acknowledgments in the legacy offline demo.
This was an independent environment on the same workstation, not a second OS.

## R. Safety invariants

The original hybrid policy remains default. Persistence requires explicit
selection. Unknown optical polarity or missing/incompatible models leave
rules effective. Focused tests covered low or failed ML at critical evidence,
saturation, loss, unavailable return, cold recovery and six abrupt process
cuts. The pinned historical forest remains
`38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c`.
No historical dataset was used for model selection or retuning.

## S. Files

Changed README.md, pyproject.toml, docs/{member-2.md,proposal-v1.schema.json,
release.md} and src/detection_engine/{__main__,delivery,lab,runtime,sources}.py.
Added src/detection_engine/{gateway,recording}.py, tests/test_sessions.py,
tools/release_candidate.py and docs/{annotation-template.json,session-template.json,
firmware-readiness.md,gateway.md,release-candidate.md,day2-batch-d.md}.
Generated demos, releases and archives remain ignored.

## T. Execution and regression record

From detection-engine in PowerShell. Commands below use original output
locations. Choose new targets for repeat runs. A separate temporary directory
was used for the byte comparison. Snapshot and cache checks used Python
standard library scripts through the project interpreter.

```powershell
$p = '.venv\Scripts\python.exe'
$m = 'generated/lab/fit/forest.model.json'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
$d = 'generated/d02d'
& $p -m pip check
& $p -m pytest -q
& $p -m pytest -q tests/test_sessions.py tests/test_stream.py tests/test_reliability.py --tb=short
& $p -m detection_engine record-demo --record "$d/check" --db "$d/check.sqlite" --mode hybrid --model $m --sha256 $pin --telemetry-every 1 --monitor-seconds 0
& $p -m detection_engine session-check --session "$d/check"
& $p -m detection_engine session-replay --session "$d/check" --mode hybrid --model $m --sha256 $pin --monitor-seconds 0
$root = 'generated/releases/day02-rc1'
$wh = "$root/wheelhouse"
$out = "$root/verified"
& $p tools/release_candidate.py build $out $wh
& $p tools/release_candidate.py verify $out $wh --sha256 8c9262282bbbe692f640802c5bbea57ac4414c2db36ed1ebcb38e1c014a5fe2d
& $p -m pip check
& $p -m pytest -q -k TEL-F
& $p -m pytest -q tests/test_sessions.py
& $p -m pytest -q -k 'untrusted_and_missing or model_failure_never_suppresses or abrupt_process_exit or durable_active_retention or rail_override or onset_during_loss'
& $p -m pytest -q
& $p -m detection_engine record-demo --record "$d/persistent" --db "$d/persistent.sqlite" --mode hybrid --model $m --sha256 $pin --review-policy persistent --monitor-seconds 0
& $p -m detection_engine session-replay --session "$d/persistent" --mode hybrid --model $m --sha256 $pin --review-policy persistent --monitor-seconds 0
```

Final workspace results were 279 passed in 10.28 s, 22 TEL-F fixtures
passed in 0.49 s, 16 session tests in 1.09 s and 16 focused safety/recovery
cases in 3.09 s. The earlier three-module run passed all 91 tests. pip check
found no broken requirements.

## U. Final preservation

[Day 02 final ZIP](../generated/backups/DAY02-final-20261215-164240/source.zip)
and [member and archive digests](../generated/backups/DAY02-final-20261215-164240/SHA256SUMS).
The 94-file snapshot extends the verified post-C allowlist with this batch's
new files, release and verification manifests and companion wheel digests.
The isolated extraction check covers all members, CRCs and SHA-256 values.
It excludes bulky generated streams, databases, recording outputs, duplicate
release binaries, environment files, credentials and caches. Keep the
separate verified offline kit. The historical model, original evaluation
artifacts and frozen partitions matched their previous manifests.
Local copies on this workstation provide no off-device disaster recovery.

## V. Git and proposed commits

Main HEAD unchanged. No staged diff, staging, commit, branch, tag, merge,
reset or push. Prior A-C work remains alongside D. No frontend, backend or
firmware changes. Proposed sequence for later review and approval only:

1. Preserve A's forest validation and numerical checks with tests.
2. Group B's experimental gates, synthetic protocol and results.
3. Group C's SQLite, queue, ACK and restart fixes with benchmark evidence.
4. Group D's serial commands, recording, replay, tests and provisional handover.
5. Add release tooling, version, templates and Day 02 reports. Review shared
   file hunks per batch. Keep local recordings, private metadata, archives,
   databases and dependency caches out of Git.

## W. Errors, corrections and remaining limits

The sandbox denied direct access to the Windows Store interpreter. Approved
execution used the existing project environment. The initial release verifier
compared an expanded import path to a Windows short-form temporary prefix.
A separate empty-venv probe reproduced the mismatch. The corrected verifier
resolves both paths and checks exact installed file identity. The first
unverified package directory was retained separately and must not be used.
No OS security control was disabled.

No physical serial communication, calibration, actual radio link, power-loss
durability or central delivery was tested. Raw diagnostics are intentionally
redacted. Integrity hashes cannot authenticate a device. An interrupted
session is quarantined rather than silently completed. Outstanding hardware
and contract blockers remain in the linked checklists.

## X. Recommended Day 03 priorities

Obtain the controlled firmware source and review its hashes and contract.
Resolve the sound and electrical blockers under qualified supervision before
any powered activity. Review notice compatibility, identity and durable ACK
semantics with Member 2. Only after explicit clearance, plan a supervised
single-node reference capture and validate its provenance, timing and replay
before broader collection. No physical or backend work has started.
