# D3-T16 | Runtime status v1

The [owner-thread sampler and publisher](../src/detection_engine/runtime_status.py) provide expiring observations. They never acknowledge, enqueue or remove durable incident events. Runtime status is opt-in. Physical registration is supported locally. Only the synthetic emulator adapter may publish.

## Location and envelope

Use `environments/synthetic/streams/{stream}/sessions/{demo_id}/runtime/current` in `demo-fireguard-local`. Each successful update replaces the same document. The authorized reader validates it against the [registration](session-binding.md) and parent session marker. Client writes are denied.

| Field | Meaning |
|---|---|
| schema | `fireguard.status.v1` |
| binding | Site, Gateway, demo ID, acquisition ID, environment and one to three room-to-node aliases. |
| detection | Healthy after the current runtime has processed an observation. Unknown at startup or on a fresh reopen. Unavailable if stopped or failed. This describes the engine loop only. |
| acquisition | Unknown before reception, disconnected after a disconnect or exhaustion, healthy only when receiving and every registered room reports HEALTHY. Otherwise degraded during reception. |
| sync | Unavailable without a working local delivery loop, disconnected for a worker deadline or unreachable pause, degraded with pending work, deferral, dead rows or other pause. Healthy requires a positive worker receipt in this process and a clean local backlog. Unknown before evidence. |
| storage | Healthy when running without a reported sync storage error, degraded on sync storage error, unavailable when stopped or failed. It does not measure free disk space or predict failure. |
| pending, deferred, dead | Separate v2 counts. Null means unavailable. Zero is an observed empty category. |
| updated_ms, expires_ms | Integer Unix milliseconds from the host clock. Expiry is exactly 35,000 ms after sampling. No database TTL service is used. |

The browser validates shape, status vocabulary, integer counts, assignment and time bounds. It hides health and counters for missing, invalid, expired, disconnected or mismatched reports. Future skew beyond two seconds is rejected. Expiry takes precedence over an offline cached snapshot. Time is reevaluated every second while the page runs. Keep clocks synchronized. An idle tab may throttle timers. A fresh report describes the last sample and can lag changes. A healthy listener alone cannot establish sender health.

## Runtime use and failures

On a newly bound synthetic Runtime, start the existing delivery worker with a matching FirestoreEmulator factory. Call `publisher = rt.start_status()` on the owner and `publisher.poll()` for the initial observation and on idle heartbeats. Processing also polls it automatically. See [the runnable fixture](../tools/check_dashboard.py). Continue to drive the existing sensor and delivery loops independently.

A monotonic gate allows an immediate sample and one attempt every 15 seconds per process. One daemon worker receives detached data through a single-slot non-blocking queue. A busy queue skips that status interval. Failed writes log a generic warning. No retry burst occurs. Timed-out publication cannot change the event worker or detection transaction. Shutdown requests a stop and waits at most 2.5 seconds for this worker. A final report can expire naturally. Worker RPCs use the existing emulator deadline. Keep a single owner of a bound checkpoint. A restart can add an immediate write and concurrent copies are unsupported.

## Spark envelope

The [official quotas](https://firebase.google.com/docs/firestore/quotas) allow 20,000 writes and 50,000 reads per day in one free database. The following counts use two-second telemetry over the half-open three-hour interval. Reserve an extra update for an inclusive endpoint and one per additional start. One status covers the entire Gateway.

| Rooms | Telemetry writes | Status writes | Marker plus one grant | Remaining daily writes for transitions and other activity |
|---:|---:|---:|---:|---:|
| 1 | 5,400 | 720 | 2 | 13,878 |
| 2 | 10,800 | 720 | 2 | 8,478 |
| 3 | 16,200 | 720 | 2 | 3,078 |

Allow about 720 additional marker lookups by the status worker, one per event adapter opening, duplicate checks and listener reads. A single viewer following a full nominal three-room run sees roughly 16,920 telemetry and status updates plus transitions, initial queries and grant checks. The same transition may be returned by both state and incident queries. Budget additional [rule-dependent reads and reconnects](https://firebase.google.com/docs/firestore/pricing). This is planning arithmetic, not a live usage measurement. The worker budget does not impose a combined Firebase quota. Keep a reserve and stop cloud dispatch before exceeding allowance. High-churn testing exceeds Spark and must stay local.
