# FIREGUARD_DAY_3_BATCH_A_REPORT

16 December 2026 | D3-T02 / D3-T02A | 0.2.0rc1

Baseline `82a552ff309d6a68728fae049f240e05eca5150d`. Offline only.
No evidence of Member 2 sign-off was found in the reviewed workspace.
All receiver decisions below are proposals for review.

## Firmware hold

No project firmware found in the source tree or entry lists of eight local
backup and release ZIPs. The [readiness checklist](firmware-readiness.md)
remains open. Request the original RoomNode and Gateway sketch entry points
(.ino or src/main.cpp), all included sources and headers including the packet
definition, redacted configuration templates, board targets, SDK and library
versions, build manifests and source revisions. Original filenames are unknown.
No private peer identifiers or credentials are needed for this review.

The reported 40-byte layout, alignment, widths, ordering, sequence rollover,
ESP-NOW peer/channel and callback compatibility are unverified. The Python
[decoder contract](contract.md) expects seven DATA tokens including the prefix,
uint32 sequence, Celsius, percent RH, integer ADC 0–4095, NaN for missing
temperature/humidity and -1 for missing analog values. Zero is valid.
115200 baud and two-second sampling are provisional. Flame polarity is unknown.

## Contract review

| Area | Current local behavior or gap | Proposed receiver decision |
|---|---|---|
| Event identity | SHA-256 over v1, source name, synthetic flag, room, kind and transition ID or elapsed time plus sequence. The key excludes measurement content. Transition IDs use truncated hashes of Python repr. | Preserve keys as opaque values. Agree on session uniqueness and canonical content comparison. |
| Device identity | Stream is a 16-hex digest of source and provenance. Room is an untrusted label. | Bind registered devices to assignment revisions and define reassignment handling. |
| Lifecycle | WATCH can open. Open, escalate and close share incident ID. A transition can yield separate incident, health and severity keys. Health alone cannot resolve an incident. | Group by transition, apply incident effects once and reconcile missing opens or late closes. Keep ML advisory. |
| Duplicates | Mock retains the first message per key in memory and ACKs even a changed body. Fresh stores with identical coordinates reproduced this conflict. | Distinguish identical repeats from conflicts. Quarantine conflicts for review. |
| Idempotency | Mock memory disappears at restart. No durable receiver evidence. | Atomically persist deduplication record and business effect. Agree retention across replay and outages. |
| ACK | Exact key and typed positive Ack permit local deletion. A lost ACK or failed delete allows repeats. | ACK only after durable acceptance. Separate transport ACK from operator acknowledgement and resolution. |
| Retry | Oldest live row blocks followers. Default retry delays are 1, 2, 4 seconds on subsequent calls. Malformed ACKs and exceptions retry. Terminal or exhausted rows remain dead and later rows can pass. | Specify deadlines, rejection classes, reconciliation owner and ordering across gaps. |
| Payload | Schema permits null incident IDs and non-incident actions on incidents, mismatched nested metadata, fractional or out-of-range ADC and weakly typed evidence. Local checkpoint checks cover only part of this. | Validate structure and cross-field semantics before acceptance. Define size limits and evidence types. |
| Time | at_s is elapsed or estimated input time. Host received_utc is separate. Device acquisition UTC, boot and uncertainty are unknown. | Keep clocks distinct and define receiver UTC and ordering scope. |
| Offline | SQLite commits checkpoint plus envelopes. Input queue is volatile. Delivery needs an explicit caller. Telemetry defaults off. Stale/offline transitions may have null seq. | Agree disk limits, replay provenance, retention, backlog monitoring and recovery procedure. |
| Version | Expanded notices still use v1. Older strict consumers may reject them. Legacy rows may retain an old notice. Physical replay can have synthetic=false. | Test reader compatibility and isolate replay independently of the flag. Agree version migration before exchange. |
| Location | B1-F1-R101 is a label. Dashboard example IDs hq, f1 and r1 use a different namespace. No verified join exists. | Supply explicit building, floor, room and device mapping with effective dates. Reject ambiguous assignments. |

Sources include [handover](member-2.md), [schema](proposal-v1.schema.json),
[gateway](gateway.md), [recovery](runtime-recovery.md), delivery, runtime,
monitor, pipeline and contract modules, and release and reliability tests.

## Verification

From the repository root in PowerShell

~~~powershell
Set-Location detection-engine
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

297 passed in 14.75 s, zero failures. The 279 baseline cases ran alongside
18 additions in [test_day3_contract.py](../tests/test_day3_contract.py).
Five observations cover fan-out, changed-content collision, retry after
restart, published lifecycle and replay metadata. Thirteen [mutation cases](../tests/fixtures/day3_contract.json)
exercise a test-only subset of proposed checks on runtime-generated examples.
They do not establish full JSON Schema conformance or remote rejection.
Only these two test assets and this report were added.

Next proposed milestone is a Member 2 review of duplicate and conflicting
keys, followed by offline receiver acceptance vectors for identical retries,
conflicts and ACK loss across restart. No production adapter is authorized here.
