# FIREGUARD_DAY_3_BATCH_D_REPORT

16 December 2026 · Managed service evaluation and integration architecture
· Documentation complete · Controller approval pending

## 1. Executive summary

For occasional academic demonstrations of one to three rooms, keep detection,
recording and recovery on the laptop. Recommend Firebase Spark with Cloud
Firestore Standard for an optional shared dashboard. Start with full
two-second synchronization. One three-hour, three-room session with one
viewer is modeled at **16,226 writes, 16,253 reads and 31.74 MiB retained**.
It fits a fresh free budget. Two such runs in one quota day exceed free
writes. No upgrade or cloud account is required for current offline work.

The main reliability risk is local. A disconnected default outbox can
fill in about 111 minutes at three rooms. Do not approve a three-hour
full-sync demonstration until capacity and nonblocking recovery are tested.

## 2. Project-wide service audit

Retain pySerial, sqlite3, psutil, pytest, NumPy, pandas, React, TypeScript,
Vite, Radix, Tailwind and Recharts. Preserve the original protocol checks,
sensor quality, temporal reasoning, fusion, incident decisions and experimental
advisory ML. Use managed authentication, persistence and subscriptions for
connected mode. Keep simulation separate. Avoid building a general-purpose
server, login service, hosted inference stack or delivery infrastructure.
See [service-first policy and broader service audit](service-first-policy.md).

## 3. Backend comparison

| Option | Fit for this demonstration |
|---|---|
| Firestore Spark | Preferred for document-level create conflicts, bounded event history and direct Python and browser SDKs. Requires write budgeting. |
| Realtime Database Spark | Strong alternative for repeated full-rate presentations. Measure downloads and tree listener behavior. |
| Supabase Free | Strong SQL portability and constraints. A free project can pause after one inactive week, adding a presentation readiness step. |
| Existing SQLite | Essential offline system of record for pending work. No remote client service or cloud quota. |

See [managed-service evaluation](managed-service-evaluation.md) for SDKs,
transactions, authentication, retention, free plans, export and lock-in.

## 4. Recommended technology stack

Python 3.13 on the operator laptop with the existing SQLite writer and a
future Firebase Admin Python adapter. Use the modular Web SDK, Firebase
Authentication and the existing React dashboard. Prefer a local static
build with optional classic Firebase Hosting. No paid Functions deployment,
Storage bucket, always-on server, SMS, email or push is required. Keep external
notifications disabled. Use supported local emulators in a later approved task.

## 5. Proposed integration

A trusted Python sender can communicate directly with Firestore. Keep the
serial loop independent of cloud latency. A bounded network worker returns
delivery results to the exclusive SQLite owner. The existing delivery call
is synchronous and cannot simply be added to the sampling loop. Use a single
projected dashboard, bounded listeners, explicit freshness and an offline
console fallback. Stop with a bounded drain, preserve pending work, detach
listeners and sign out. See [design and presentation runbook](firebase-integration-proposal.md).

## 6. Data model

Use one reviewed site registry with one to three active bindings between
building, floor, room, Gateway, RoomNode and UI ID. Freeze its revision for
each session. Immutable start/end markers and two room subcollections hold
samples and events. One document is both the stored event and receipt.
Private conflict evidence is isolated. Preserve original v1 keys and bytes.
No room registration or session migration was performed.

## 7. Reliability

Only a committed create or exact existing receipt earns a positive ACK.
Compare canonical immutable bytes after an uncertain response. Preserve
the original and quarantine conflicts. Use ordered incident transactions
and hold missing predecessors for review. Keep ACK, operator awareness and
rule resolution distinct. A new process must recover its original session
binding. Keep replay isolated even if synthetic=false. The current mock
remains in-memory. Actual cloud durability and recovery have not been tested.

For an empty dedicated run evaluate a 75,000-row capacity target with disk
and load checks. It covers the modeled four-envelope sample fan-out of
64,800 plus a margin, subject to additional events. Today the Gateway does
not expose the limit. Pause cloud dispatch during outages instead of burning
through retries. Dead and pending rows both consume capacity.

## 8. Cost and scalability

Modeled total writes, including two markers and eight transitions per room

| Rooms | 15 min | 30 min | 60 min | 120 min | 180 min |
|---:|---:|---:|---:|---:|---:|
| 1 | 460 | 910 | 1,810 | 3,610 | 5,410 |
| 2 | 918 | 1,818 | 3,618 | 7,218 | 10,818 |
| 3 | 1,376 | 2,726 | 5,426 | 10,826 | 16,226 |

The maximum run leaves 3,774 writes before other project usage. Prefer one
screen. Three viewers approach 50,000 daily reads. With two writes per
sample the maximum session exceeds quota. Compare 2,186 writes for
15-second summaries, 26 for event-only and 2,966 for a ten-minute full-rate
hybrid window per room. Those are optional alternatives. The [complete
usage analysis](cloud-cost-analysis.md) includes all fifteen scenarios,
size and listener assumptions, repeats, margin and cleanup costs.

## 9. Security architecture

Use verified operator identities with site and environment claims. Deny
web mutations and unrestricted reads. Restrict the privileged writer
through IAM and protect local credentials. Never put secrets in the
browser, firmware, source or logs. Use distinct physical, synthetic and
replay destinations. Disable all external delivery. See [proposed rules
and access tests](cloud-security-proposal.md). No rules were deployed.

## 10. Official references

- [Firebase pricing](https://firebase.google.com/pricing) and [billing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans)
  support Spark without payment details. Linking billing switches to Blaze.
- [Firestore pricing](https://firebase.google.com/docs/firestore/pricing)
  documents 20,000 writes, 50,000 reads and 20,000 deletes per day,
  1 GiB storage and 10 GiB outbound per month for one eligible database.
- [Realtime Database billing](https://firebase.google.com/docs/database/usage/billing)
  and [Supabase pricing](https://supabase.com/pricing) describe alternative limits.
- [Python create behavior](https://docs.cloud.google.com/python/docs/reference/firestore/latest/google.cloud.firestore_v1.document.DocumentReference),
  [transactions](https://firebase.google.com/docs/firestore/manage-data/transactions),
  [server IAM](https://firebase.google.com/docs/firestore/security/iam)
  and [Emulator Suite coverage](https://firebase.google.com/docs/emulator-suite)
  support the proposed design. FCM is outside the listed emulators.
- Classic Hosting transfer figures differ between the [price table](https://firebase.google.com/pricing)
  and [Hosting guide](https://firebase.google.com/docs/hosting/usage-quotas-pricing).
  Respect both 360 MB/day and 10 GB/month until confirmed in the project.

## 11. Implementation roadmap for separate approval

1. **Next task** — offline capacity and recovery rehearsal. With synthetic
   inputs simulate all three rooms for 180 minutes, network unavailable,
   then restart and drain. Test the default limit and candidate capacity,
   peak disk/WAL use, observed timing, interruption, dead rows, C01, no
   silent loss and unchanged detection results. No live services required.
2. Approve room registration, session lineage, replay isolation, IAM and SDK
   dependency choices with the controller and Member 2. Resolve legacy rows.
3. Build a separate emulator-only adapter and read-only dashboard. Test Auth,
   Rules, bounded listeners, conflicts, ordering, outage and exit scenarios.
4. Only after approval, validate one short Spark demonstration and actual
   usage. Expand to three rooms gradually. Measure startup, stop, cloud lag,
   catch-up rate and retained bytes before scheduling a maximum presentation.

## 12. Owner assistance required

Confirm site mapping, intended number of simultaneous viewers, same-day
rehearsal schedule, retention horizon, trusted laptop and authorized operator.
Supply the original Room1.ino and sanitized Main Unit project with board and
core details. No credentials are requested.

## 13. Remaining blockers

Neither firmware sketch was found. No paths or hashes can be reported.
Hardware remains on hold. Cloud identity, registration, outbox dispatch,
capacity and dashboard wiring remain unimplemented. No real quota consumption,
provider IAM test, SDK installation or external notification occurred.

## 14. Git and regression verification

Branch main at `be00629798043190222220ef0034cf659b8f257e`, version 0.2.0rc1.
The two tracked edits to delivery.py and test_day3_contract.py plus untracked
day3-batch-c.md predated this batch. Tracked diff remains 75 insertions and
4 deletions. Git warned about eventual LF-to-CRLF conversion on those files.
Batch D added only this report and the five linked local documents. No
staged changes, commit or push.

Exact PowerShell command from the repository root

~~~powershell
Set-Location detection-engine; $env:PYTHONDONTWRITEBYTECODE='1'; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
~~~

**322 passed in 10.19 seconds**. Exit 0, no failures or pytest warnings
reported. No regression cases were added or changed. This confirms the
existing offline suite only. No cloud or hardware verification was attempted.
Stop here pending controller approval.
