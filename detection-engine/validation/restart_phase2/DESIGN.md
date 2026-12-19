# Restart Phase 2 | Selected architecture

Recorded before implementation. This is an offline engineering candidate. The safety boundary is local indication, with no control or cloud authority.

## Decision

Require authenticated, **post-receipt proof for every admitted sample**. Never infer freshness from a larger counter, session ID, time, address or resumed serial link. The node attests only its latest acquisition, on a new challenge bound to the complete signed frame. Relative order remains durable across reconnect. Immediately journal and signal critical observations before waiting. Confirmation may take an extra round trip. Loss of the reply must leave visible evidence.

Current means **verified at the responding node when it answered this challenge**, within a bounded local receive interval. A device may reset between sending that proof and its arrival. Those two executions are observationally identical to the host until further evidence arrives. Even bidirectional communication cannot prove that the device is still running at decision time. No physical safety clearance follows. A proof never asserts fire ground truth.

| Alternative | Benefit | Why insufficient alone |
|---|---|---|
| Monotonic generation plus per-generation counter | O(1) order, cheap routine writes, handles missing sequence 1 | Phase 1 admitted 144 retired frames before learning of the next generation. |
| Explicit boot announcement | Can invalidate prior work sooner | Loss, reordering, delayed boot or a joint reboot leave uncertainty. Every packet repeats identity here. |
| Anonymous boot identifier | Detects conflicting re-use even if a numeric counter rolls back | Unseen identities cannot be ordered. |
| Per-session challenge or periodic lease | Lower traffic | Delayed packets inside the last grant still look fresh. |
| Durable global sample counter | Reduces reuse when written before use | More storage writes or gaps, hidden restart boundaries and the same freshness problem. |
| Receiver challenge per observation | Demonstrates the latest signed acquisition after host receipt without synchronized clocks | Extra traffic and latency, partition can prevent all confirmations. Requires trusted firmware, key custody and nonce uniqueness. Chosen with independent immediate unconfirmed reporting. |

## State machine

1. Provision a distinct 32-byte HMAC key per assignment and matching receiver registration in a separate authorized operation. Every node must have a pre-enrolled durable generation record. No automatic first-use or automatic recovery from absent storage. Increment, commit and read back before signed data. On failure or exhaustion use only signed unavailable-generation reports when a key exists. Rotate before sequence zero. Use a random boot discriminator to expose same-generation reuse.
2. A receiver owns one binding and one exclusive SQLite store. Verify source, canonical encoding, length, HMAC, generation, boot discriminator, counter and order. New data enter **pending**. Immediately journal potential hazards with an explicit unverified advisory. Old generations are **retired**. Older positions are **historical**, equal immutable observations are **duplicates**, changed bodies or conflicting boot identity are **conflicts**. Neither stale nor ambiguous inputs can train, change the peak or advance recovery.
3. Issue a unique 128-bit challenge for the signed data tag. Accept a signed response only for that pending tag, room and challenge inside one second. Any newer candidate supersedes pending work. Never restore a live challenge from disk. On lost proof, expiry, disconnect or cold reopen mark coverage uncertain. A fresh data packet can begin a new exchange. Historical signed samples cannot obtain a new proof from a rebooted node under the assumed device behavior.
4. A successful proof advances the cursor atomically with measurement state, incident continuity and any outbox effects. A changed generation resets that room's feature and learning windows and ML streak. Hold active peaks across gaps. Require existing qualified recovery after interruption. Keep unresolved critical evidence visible independently of current severity. Invalid channels use existing validation and usable sibling overrides.
5. Original serial recordings and v1/v2 checkpoints remain explicit historical formats. Reject version downgrade and automatic database conversion. Require controlled handoff to a new acquisition. Disable unsupported legacy recording and export in this lane until their provenance contracts are approved.

## Boundaries and verification targets

A single receiver per binding, independent per-device keys, a healthy monotonic host timer, fresh unpredictable nonces, authenticated enrolled firmware and a trustworthy persisted floor are assumptions. HMAC protects integrity and origin under those assumptions. It provides no confidentiality or proof against key compromise. A coherent rollback of all trusted state requires an independent external anchor. Key provisioning and physical qualification are outside this authorization.

For synthetic validation require zero admission-order errors, no already-retired confirmations, immediate indication for every decoded ambiguous critical input, zero accidental active clears and zero unexplained differences in protected regressions. Test pre-proof and post-proof crashes separately. Target sub-100 ms p99 host processing excluding radio and a 1 s maximum accepted response interval, compared with the 2 s sampling cadence. Measure actual latency separately from simulated proof delay. Loss of a critical burst before any bytes arrive is inherently unobservable.

[Espressif ESP-NOW](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/network/esp_now.html) gives a 250-byte v1 payload ceiling. [NVS](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/storage/nvs_flash.html) requires explicit commit. Follow [ESP32 random source conditions](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/random.html) and [Python HMAC guidance](https://docs.python.org/3/library/hmac.html) for comparison. Actual target use needs independent verification.
