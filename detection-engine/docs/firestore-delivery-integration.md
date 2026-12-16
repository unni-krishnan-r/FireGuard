# D3-T11 | Emulator delivery integration

16 December 2026 · Explicit opt-in for synthetic and replay tests. The Gateway default, live mode and dashboard remain disconnected. No change to incident authority, thresholds, advisory ML, local two-second schedule, firmware, event schema, stored bytes or SQLite transaction boundaries.

## Interface and scope

Use [Runtime](../src/detection_engine/runtime.py) with an approved disposable local source and its own checkpoint. Under the [isolated test environment](firebase-emulator-setup.md), the API is

~~~python
from detection_engine.firestore_emulator import FirestoreEmulator

with Runtime(cfg) as rt:
    delivery = rt.start_delivery(lambda: FirestoreEmulator(source), budget=100, rate=3)
    for item in inputs:
        rt.process(item)
    # During idle time call delivery.poll() on the same owner to collect and advance.
~~~

The runtime automatically polls after processing each input. Poll explicitly on a timer if idle or draining backlog. Context exit stops dispatch and performs a bounded wait. It does not flush all remaining events to Firestore. Pass a factory capturing only immutable source configuration. No physical source is authorized.

[FirestoreEmulator](../src/detection_engine/firestore_emulator.py) requires the fixed demo ID and both loopback environment variables, rejects conflicting project settings or an explicit credential path and uses a named Admin app with anonymous Google credentials. It checks the actual SDK endpoint before first use. The endpoint attribute is private to the pinned SDK. Reverify after upgrades. It never obtains default production credentials.

Replay is identified by the source prefix before checking the synthetic flag. A replay of measured data can have synthetic false. Synthetic and replay paths are separated at `environments/{lane}/streams/{existing_stream}/events/{existing_key}`. Source, notice, room, stream and v1 identity are checked before dispatch. Use disposable unique sources for independent demos. This emulator namespace is not a production session registry. Previous [binding requirements](room-session-registration.md) remain open for live integration.

## Commit and acknowledgement

- [Store](../src/detection_engine/delivery.py) retains its exclusive SQLite connection and original atomic checkpoint. Selection takes one due non-dead head, verifies its checksum and identity, and returns an immutable snapshot. The synchronous path shares selection and completion with the new worker.
- The [bounded worker](../src/detection_engine/background.py) accepts only the canonical serialized body. One request and one result slot permit a single outstanding event. It reconstructs a private dictionary on its own thread. The worker never reads or writes the database. Concurrent synchronous draining is rejected.
- Use [DocumentReference.create](https://docs.cloud.google.com/python/docs/reference/firestore/latest/google.cloud.firestore_v1.document.DocumentReference) with the existing body and checksum. Require a committed write result with update time. An existing target triggers a fresh read. Exact document equality yields a positive ACK. Different content yields terminal C01 rejection without mutation. No alternate key, overwrite or duplicated effect.
- The owner rechecks the pending snapshot, including retry state. Only a typed matching positive ACK can delete it. A stale result has no effect. An invalid ACK follows the existing retry rules. Terminal conflicts remain dead and available for reconciliation. Pending and dead rows both occupy storage.
- Each SDK RPC has a maximum two-second timeout and implicit retries disabled. A duplicate can need two RPCs. Timeout, unavailable transport, service error, permissions, quota, invalid configuration and unexpected exceptions pause background dispatch with an explicit status. The same pending head remains intact. Review the condition, then call delivery.resume() from the owner or restart under a new reviewed budget. The synchronous interface retains its existing finite retry behavior.
- Default shutdown join is 2.5 seconds, configurable from 0 to 5. A late worker can finish a remote write after owner shutdown. It cannot acknowledge SQLite independently. The next process repeats the same create and reconciles the receipt. A thread join cannot force a native RPC to stop. Treat an interrupted send as an unknown outcome.

## Budget and capacity

An explicit local budget of 0–20,000 counts dispatched attempts including duplicates and failures. Rate defaults to three attempts/s, maximum 100. There is no burst queue. The owner reports budget_exhausted and stops scheduling. A new worker needs an explicitly chosen budget. Counters are per worker and do not survive restart. They cannot measure remaining project quota or independently enforce a daily limit across runs.

[Firestore free quota](https://firebase.google.com/docs/firestore/pricing) includes 20,000 writes and 50,000 reads per day. Deduct other runs and reserve markers and conflict reads separately. Batch F's mixed three-room case projected 16,286 writes with markers. Repeated sensor loss projected 48,422. An unavailable or slow network, a paused head or a depleted budget can leave the outbox growing.

**Open storage issue.** The [75,000-row preset](gateway-capacity-configuration.md) and 10,000 default remain. A committed ACK frees a slot only after the owner applies it. Polling after a checkpoint cannot guarantee room for that checkpoint. If the entire group cannot fit, SQLite rolls back and capture can stop even on a critical incident. Preserve the database, WAL and recording for review. No telemetry was silently evicted. A separate controller decision is needed on independent local incident persistence.

## Client authorization boundary

[Firestore rules](../../firestore.rules) allow reads only for an authenticated UID with an Admin-created operator grant under the specific lane and stream. Client access to grants and all client writes are denied by default. Admin SDK access [bypasses client rules](https://firebase.google.com/docs/firestore/security/get-started). Immutability is enforced by adapter behavior for this trusted writer. No production IAM, authenticated node identity, durable session migration or cross-writer incident ordering has been established.
