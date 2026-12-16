# Managed storage decision for a portable demonstration

Official documentation reviewed for the 16 December 2026 planning report.
All service choices remain proposals. No live project was accessed.

## Decision

Use the existing Python and SQLite engine for detection and recovery. For
one shared presentation dashboard choose **Firebase Spark, Cloud Firestore
Standard in Native mode, email/password Authentication and optional classic
Hosting**. Use the official Python SDK directly on the trusted laptop. Start
with one immutable write per admitted two-second telemetry event. Do not
mirror each reading into a second latest-state document.

The [load analysis](cloud-cost-analysis.md) gives the decisive boundary.
One maximum session fits the modeled daily budget with one or two viewers.
Two such sessions on one quota day do not. If repeated long sessions with
every reading online become routine, re-evaluate Realtime Database first.
For a presentation without reliable internet, use local capture and detection.
A simulated frontend is not evidence of live local dashboard integration.

## Alternatives

| Criterion | Firestore Standard | Firebase Realtime Database | Supabase Free | Existing SQLite |
|---|---|---|---|---|
| Python | Admin SDK and Google Cloud Firestore client | Admin Python SDK with blocking writes and transactions | supabase-py or PostgreSQL drivers | Python sqlite3 already used |
| React and TypeScript | Modular JS SDK, bounded queries and onSnapshot | Modular JS SDK, path and child listeners | supabase-js with typed Postgres changes | No remote browser listener. Use current console, recording or separately approved local UI bridge. |
| Durable acceptance | Committed document create, exact-key read on conflict, multi-document transactions | Transaction at exact event child, await committed value. Atomic path updates alone cannot compare existing data. | Unique key with SQL transaction or reviewed database function comparing canonical bytes. Wait for committed result. | Local transaction commits room and outbox together. This is sender persistence only. |
| Duplicates and conflicts | Deterministic document ID, immutable canonical bytes and conflict record | Deterministic child plus transaction compare. Avoid push-generated retry keys and listening to the whole tree. | Unique constraint plus byte comparison. Blind upsert or ignoring conflict is insufficient. | Local pending conflict guard. Batch C mock forgets after restart. |
| Identity and access | Firebase Auth, client Rules and separate IAM for Python | Firebase Auth and tree Rules. Full Admin access needs restrictions. | Auth and Postgres RLS. Privileged service role bypasses RLS. | Windows user and file permissions. No managed multi-user Auth. |
| Disconnection | Optional browser cache. Python server library has no offline queue. Transactions require connectivity. | Web persistence ends with session. Python still requires an outbox. | Keep local queue, query missing receipts on reconnect. Do not rely on subscriber replay. | Existing offline writer, capacity and disk limits apply. |
| Retention and export | Manual approved archival with SDK reads and deletes. Managed export/import and TTL deletes require billing. | Retain scoped JSON and archive subtrees. Budget download volume. | SQL retention and CLI db dump for off-site exports. | Local SQLite backup with a consistent snapshot plus sealed session files. Checkpoint alone omits acknowledged history. |
| Growth and lock-in | Easy indexed session queries. Provider-specific rules, indexes and operation billing. | Low write-volume sensitivity, but bandwidth grows with listeners and tree size. Provider-specific paths and rules. | Strong relational portability, more SQL, RLS and Realtime administration. | Portable single file on one host, unsuitable for a shared remote database. |
| Demo startup | No dedicated API to start. Check quotas, Auth and connectivity. | Similar startup, tune path subscriptions and measure traffic. | Verify and resume inactive free projects before presentation. | Fastest, no cloud dependency. |

### Quotas and billing

- [Spark and Blaze](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans).
  Spark needs no payment information to start. Linking Cloud Billing changes
  the project to Blaze and requires a payment method. Exceeding Spark limits
  may interrupt that service. Never auto-upgrade. Recheck project usage before
  each rehearsal. Free usage is shared across the project's clients.
- [Firestore Standard](https://firebase.google.com/docs/firestore/pricing).
  One eligible database per project, 1 GiB stored, 10 GiB outbound per month,
  50,000 reads, 20,000 writes and 20,000 deletes per day. Daily counters reset
  around midnight Pacific time. [Managed export](https://firebase.google.com/docs/firestore/manage-data/export-import)
  requires Blaze. Avoid paid backup, restore, point-in-time recovery and TTL.
- [Realtime Database Spark](https://firebase.google.com/pricing) includes
  100 simultaneous connections, 1 GB stored and 10 GB downloaded per month.
  [Outbound traffic](https://firebase.google.com/docs/database/usage/billing)
  includes protocol, encryption and connection overhead. It has no Firestore
  per-document charging model. Measure real traffic before selecting it for
  high-frequency repeated presentations.
- [Supabase Free](https://supabase.com/pricing) lists two active free projects,
  500 MB database size, 5 GB egress, 50,000 monthly active users, 200 peak
  Realtime connections and 2 million messages monthly. Inactivity for one
  week can pause a free project. [Free plan scope](https://supabase.com/docs/guides/platform/billing-on-supabase)
  depends on organization ownership. No paid plan is assumed. Signup payment
  verification for a particular owner was not independently established.
- SQLite needs no cloud billing account. Disk, backup and the operator laptop
  remain local responsibilities. [SQLite WAL](https://sqlite.org/wal.html)
  requires same-host access and supports one writer at a time.

### Ancillary services

Use pre-created [email/password accounts](https://firebase.google.com/docs/auth/web/password-auth)
for a handful of operators. [Auth limits](https://firebase.google.com/docs/auth/limits)
include 150 password-reset emails per day on Spark and only five email-link
sign-in emails daily. Do not depend on phone verification, SMS or email links.
[FCM](https://firebase.google.com/pricing) is listed at no charge. Keep it
disabled. [Functions deployment](https://firebase.google.com/docs/functions/get-started)
requires Blaze. Omit Functions, App Hosting, Cloud Storage buckets and paid
export jobs.

For classic static Hosting, the [pricing table](https://firebase.google.com/pricing)
lists 10 GB storage and 360 MB/day transfer. The [Hosting usage guide](https://firebase.google.com/docs/hosting/usage-quotas-pricing)
describes 10 GB/month transfer. Treat both as planning ceilings until the
project console confirms enforcement. Local static serving avoids this
dependency. Hosting traffic and Firestore reads are separate.

## Technical references

- [Admin Python prerequisites](https://firebase.google.com/docs/admin/setup)
  list Python 3.10+ with 3.11+ recommended. FireGuard's 3.13 satisfies
  the version floor. Verify the exact package combination separately.
  [Firestore client options](https://firebase.google.com/docs/firestore/quickstart),
  [transactions](https://firebase.google.com/docs/firestore/manage-data/transactions),
  [listeners](https://firebase.google.com/docs/firestore/query-data/listen)
  and [offline cache support](https://firebase.google.com/docs/firestore/manage-data/enable-offline).
- [RTDB Admin writes](https://firebase.google.com/docs/database/admin/save-data),
  [access levels](https://firebase.google.com/docs/database/admin/start)
  and [web reads, transactions and offline behavior](https://firebase.google.com/docs/database/web/read-and-write).
- [Supabase Python](https://supabase.com/docs/reference/python/introduction),
  [Realtime](https://supabase.com/docs/guides/realtime/postgres-changes),
  [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security)
  and [free-tier backup guidance](https://supabase.com/docs/guides/platform/backups).

No vendor automatically resolves FireGuard's identity, replay or lifecycle
semantics. Keep a provider-neutral export of approved session metadata and
canonical event envelopes. Reconcile counts and hashes before retiring data.
