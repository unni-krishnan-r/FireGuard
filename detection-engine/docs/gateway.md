# Gateway acquisition, recording and replay | RC1

**Experimental software. No physical ESP32 verification or fire-safety validation.**
Use the offline path below. Physical work remains subject to all
[hardware hold points](firmware-readiness.md). The live and replay commands
never dispatch messages to a network or emergency service.

## Offline recording exercise

From the engine root after [setup](release-candidate.md), in PowerShell:

```powershell
$p = '.venv\Scripts\python.exe'
$run = Join-Path 'generated' ([guid]::NewGuid().ToString())
$model = 'generated/lab/fit/forest.model.json'
$pin = '38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c'
& $p -m detection_engine record-demo --record "$run/session" --db "$run/mock.sqlite" --metadata docs/session-template.json --mode hybrid --model $model --sha256 $pin --telemetry-every 1
& $p -m detection_engine session-check --session "$run/session"
& $p -m detection_engine session-replay --session "$run/session" --speed 0 --mode hybrid --model $model --sha256 $pin
```

The demo injects a two-room mock device, virtual time, a disconnect, a
reconnection, malformed frames and a scripted critical excursion. It records
the inputs and separately logs decisions, then drains the local outbox into
an in-memory receiver with one retry. No COM device is queried or opened.

## Future supervised Gateway operation only

Discovery lists device names and optional USB vendor/product IDs, without
opening a serial connection or printing serial numbers. No result proves
device identity. An authorized operator must correlate the actual Gateway
with the OS device inventory and an independently confirmed equipment
assignment. Resolve ambiguous or changing assignments before selection.
Close any competing serial monitor. Never select a port by list position.

```powershell
& $p -m detection_engine ports
```

**Example only, blocked until approval.** COM_EXAMPLE is a placeholder.
Use a new restricted output folder and edit a copy of session-template.json.
Do not put passwords, network diagnostics or personal data in notes.

```powershell
& $p -m detection_engine live --port COM_EXAMPLE --room B1-F1-R101 --source gateway01 --baud 115200 --timeout 1 --retries 3 --retry-delay 0.5 --duration 300 --mode rule --optical unknown --db "$run/live.sqlite" --record "$run/acquisition" --metadata docs/session-template.json --monitor-seconds 5
```

* Repeat --room for expected rooms. The list seeds heartbeats, not an
  allowlist. Additional valid rooms are observed up to runtime capacity.
  Use one stable, opaque --source code per Gateway. The single reader opens
  only the explicitly selected enumerated device. The serial driver uses its
  8N1 defaults. Device identity is not authenticated.
* --duration is in host elapsed seconds. A healthy read loop stops on the
  next applicable heartbeat. I/O timeouts and retries can extend wall time.
  Omit it to run until interruption or source exhaustion. Ctrl+C closes
  resources and leaves any recording incomplete. Prefer finite sessions
  for supervised capture. A completed interval can contain no valid data.
  Inspect quality and coverage before accepting it.
* Recording is optional for live. Always supply a dedicated local --db.
  Never put it inside the recording directory. Restore requires the same
  source, room context and settings, plus an independently known continuing
  --origin greater than the last saved elapsed clock. Do not guess elapsed
  downtime or discard an active checkpoint. If continuity is unknown, pause
  for reconciliation. See [recovery](runtime-recovery.md).
* The default is rules with unknown optical polarity. Do not infer a profile
  from one observation. Only the approved compatible falling profile can use
  the pinned synthetic model. Hybrid requires --mode hybrid, --model and
  --sha256. Incompatibility or failure leaves rules effective. The original
  hybrid policy remains the default. --review-policy persistent is opt-in.
  No ML score can clear or veto an applicable critical rule.
* Local transition events are queued. --telemetry-every N samples sequences
  divisible by N for the outbox, default 0 disables telemetry export.
  The recorder independently retains every input. Live does not drain to
  the mock. Watch pending and dead counts and disk budget. Stop and reconcile
  before capacity exhaustion. There is no actual backend.
* Structured terminal reports include source state, current room fields,
  last valid values with elapsed timestamps, health, severity, active status,
  gap events, counts, model mode and backlog. Set --monitor-seconds 0 to
  suppress periodic reports. A valid raw value can still be clipped or stuck.
  Last valid values are historical. NORMAL does not guarantee safety.
  Disconnect never clears an active incident. Retry exhaustion stops with
  an error. Check permissions, selected port and exclusive ownership.

## Session format fireguard-session-1

Use one new directory per session. Capture is streaming, with room-bounded
counters and per-frame records. Heartbeats can multiply storage by room count.
Restrict access to recordings and databases. No encryption is provided.

| File | Contents |
| --- | --- |
| session.json | Random session ID, host start UTC, source type, synthetic flag, declared context, expected rooms, serial settings, rule settings, release, model format and actual trusted digest if loaded, requested/effective mode, policy, origin and resume flag |
| observations.jsonl | Ordered input index, session ID, host received UTC, elapsed seconds, normalized DATA text before line terminator, kind, reason, room, sequence, fields with value and quality, session-local continuity and provisional gap |
| decisions.jsonl | Corresponding input index and separate derived snapshot or null for no publication. Includes active flag, action, severity, health, reasons and advice |
| summary.json | Host end UTC, total input count, counts by kind, per-room quality and sequence diagnostics and runtime summary |
| manifest.json | Final seal with session ID, complete flag and SHA-256 for the four files. Keep a trusted digest of this manifest separately |

Only compatible DATA rows carrying a reading retain raw ASCII line text.
LF/CRLF are normalized away. Diagnostics, arbitrary malformed text and partial
lines keep classification and reason only, because device logs may contain
secrets. Empty reads advance room time. Disconnect and reconnect boundaries
are visible through disconnect rows, following input and terminal status.
A temperature or humidity nan and ADC -1 become unavailable/null. Out-of-range
numbers become invalid/null while the retained DATA text remains auditable.
ADC zero is real raw zero. Device ID, boot ID, Gateway hardware ID, device
acquisition UTC and uptime remain null. The host clock is not a device clock.

Raw input is flushed before detection. The decision line follows processing
and SQLite commit when applicable. Streams are flushed each line, synced and
closed at orderly finish, then a manifest is published. This is not a joint
filesystem/SQLite transaction or a power-loss guarantee. Storage faults stop
acquisition, close the reader and propagate an error. A line may precede its
checkpoint, or a checkpoint may precede the decision line. A missing or
invalid seal means incomplete even if incomplete.json could not be written.
Quarantine incomplete sessions, preserve the checkpoint and original bytes,
and reconcile independently. Never append to, relabel or manually seal them.

## Replay and dataset acceptance

Session-check verifies the fixed file set in the manifest, hashes, aligned
indices, elapsed ordering, source flags, normalization and per-room summaries.
A hash is not proof of who created a dataset. Use trusted local files.
Inspect each room's unavailable and invalid field counts, duplicates, gaps
and late fills. Gap sizes indicate provisional missing sequence positions,
not measured packet loss. Invalid sensor records do not advance the tracker.
For room analysis, group by session_id and room and keep input index order.
Associate ticks and global disconnects. Do not split or edit the sealed source.

Session-replay revalidates DATA, uses the recorded elapsed time including
silence and keeps the original session ID and source type in its report.
Processing generates fresh host UTC. --speed 0 runs accelerated, 1 inserts
recorded inter-input sleeps and 2 halves them. Detection uses the same
recorded times regardless of pacing. Supply the same model, mode and policy
for parity. A fresh optional --db keeps replay events separate. The replay
source is distinct, so IDs and host times can differ. The comparison checks
every snapshot, including abstentions and null output, excluding generated
identifiers. A resumed live session depends on preceding state that is not
recreated by replay of just that directory. Legacy CSV replay remains
available with assumed cadence and no reliable original timing.

## Supervised dataset governance

The six optional notes are strings up to 512 characters or null. Record
hardware revision, firmware hash/version, module identifiers by room,
calibration status and evidence reference, environmental context and room
assignment. Unknown stays null. Use a supervisor-approved register for
changes over time. Record enrollment and calibration separately per device.

Keep independent annotations outside the sealed directory. Use one copy of
[the annotation template](annotation-template.json) per room and half-open
elapsed interval. Reference the session manifest hash, observer code,
independent evidence, timing uncertainty and review state. Unknown is not a
negative label. Never generate labels from alarms, ML scores or scripts in a
physical dataset. Do not use future frames in features. Separate mock,
synthetic, replay and original supervised collections. Reserve whole sessions,
devices, sites and collection periods before fitting. Keep repeated replays
with their parent, fit preprocessing on training only and freeze an independent
test set before selection. No physical model training was performed.
