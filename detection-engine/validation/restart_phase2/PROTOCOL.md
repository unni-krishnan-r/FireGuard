# FG3 protocol and safety state machine

[Decision](DESIGN.md) · [Code map](IMPLEMENTATION.md) · [Residual risks](RISK_REGISTER.md)

## Wire contract

The radio path is RoomNode → Gateway → serial host, with one reverse request per eligible sample. Fields are bytes with fixed offsets. Every radio frame ends with the first 16 bytes of HMAC-SHA-256 over all preceding bytes, using the enrolled node's private key. The four-byte prefixes provide domain separation. Verify tags before treating any identity or measurement as authenticated. The Gateway checks sender address and room but holds no signing key. Plaintext remains visible over radio and on the local serial link.

| Bytes, inclusive | Data / unavailable | Request / proof |
|---|---|---|
| 0–3 | `FG3D` for a reserved generation, `FG3U` for unavailable persistence | `FG3Q` host challenge, `FG3P` node answer |
| 4–19 | Room, 1–15 canonical ASCII bytes with zero padding | Same |
| 20–35 | uint32 sequence, float32 °C, float32 relative humidity, int32 MQ-2 | 16-byte data tag |
| 36–51 | int32 optical ADC, uint32 uptime ms, uint64 generation | 16-byte host nonce |
| 52–67 | 16-byte boot discriminator | 16-byte control tag |
| 68–83 | 16-byte data tag | Absent |

The 40-byte block at offset 4 uses the existing ESP32 Reading ABI with static size and offset checks and a little-endian compile guard. The receiver uses explicit little-endian unpacking. DHT channels round to the existing single-decimal resolution. Uint32 sequence range is 1 through 4,294,967,295. Generation zero is reserved for unavailable storage. The host never orders by uptime. A new generation and discriminator precede rollover. Rotation conservatively triggers the same learning reset as power-on.

Serial inbound uses `DATA3,` plus lowercase hex for the exact data or proof frame and LF. Outbound uses `ASK3,` plus lowercase hex of the request and LF. Line lengths including LF are 175, 143 and 142 bytes respectively. The host accepts the existing framed CRLF convention. It does not retain arbitrary diagnostic text. The Gateway bounds requests, accepts LF only and drops oversize commands through the next LF. Both sides look up registered rooms. A misplaced or repeated key across installations would defeat assignment isolation, so key management remains a separate release gate.

One successful exchange uses 220 raw radio payload bytes. Three rooms at 0.5 Hz offer 330 bytes/s versus 60 bytes/s for legacy one-way radio data. At 115200 baud 8N1 the approximate serial loads are 4.14% inbound and 1.85% outbound. These figures exclude diagnostics, headers, collisions and retries. Firmware queues contain 20 × 85 B at the Gateway and four × 68 B at a node before RTOS overhead. Queue overflow, disconnect or submission failure can lose an observation. The Gateway reports receive drops. A lost challenge or proof expires at the host. There is no reliable radio resend log.

## Observation lifecycle

```text
                  challenge generated only after data arrival
UNVERIFIED ─────► AWAITING PROOF ─────► VERIFIED AT RESPONSE
     ▲                │   ▲                     │
     │                │   └── newer candidate ──┘
     └─ restart, expiry, disconnect, storage fault, conflict

Separate durable record for critical observations
RECEIVED ─► UNCONFIRMED ─► VERIFIED on matching timely proof
                  └──────► unresolved review on lost proof or conflict
RETIRED / HISTORICAL ────► historical advisory only
```

- The receiver starts with no grants. Durable heads are restored under the same binding and policy. No outstanding nonce survives process restart. Every data frame announces its boot, so packet 1 is dispensable. There is no transport-wide generation reset.
- Only the newest eligible candidate is held per room. A repeated pending body waits on the same request. A superseding packet replaces the request, while a late lower packet cannot displace it. A response repeats the data tag, room and nonce under a different authenticated prefix. A node verifies the challenge against its current sample and answers only while that sample is younger than the 2 s acquisition interval. It invalidates prior work before sampling again.
- The host accepts only a matching proof at a nonnegative elapsed delay ≤1 s from data arrival. A nonce demonstrates causality. A monotonic local clock bounds waiting. Neither a shared wall clock nor uptime establishes identity. The serial path uses host elapsed time, including the resumed origin. Host suspend, clock behavior and real response-time tails need physical qualification.
- On verification, recheck the durable order, advance the cursor and apply the existing detector at proof receipt. Preserve the incident ID and peak. Restart resets only that room's reference, window, recovery and advisory streak. Invalid records retain separate quality handling. Silence and interruption break recovery. Storage errors terminate this owner. Never continue a failed in-memory state.
- The strongest claim is that the currently enrolled key holder attested this exact reading as latest **after receipt of the challenge**. A reset immediately after signing remains invisible until subsequent evidence. Timing integers in the simulations model event order. Their elapsed times are not over-air measurements.

## Evidence policy

| Input | Operator information and local persistence | Effect on live decisions |
|---|---|---|
| Authenticated current critical | Write an immediate warning and journal entry at data receipt. Resolve that entry with the verified commit. | Existing rule override may open or escalate. |
| Authenticated lower generation | Mark retired relative to the durable floor and preserve critical body as historical. Possible device rollback still needs review. | No learning, rebase, open or clear. |
| Delayed reading behind accepted sequence | Mark historical. Preserve critical evidence separately, including late data that never entered the live window. | No backdated decisions. |
| Duplicate at current head or pending coordinate | Count repeats and coalesce identical critical bodies. A changed tag at the same coordinate is a conflict. | No duplicate effects. A pending duplicate cannot confirm itself. |
| Missing proof, lost response, changed body, unknown generation, legacy or readable bad tag | Unconfirmed critical warning, durable critical body and unresolved count. `FG3U` and conflicts are also recorded without critical values. No automatic trust from a timeout. | Hold active incident recovery. A later verified critical can still escalate. A timely new challenge for the identical sample can resolve its own row. |
| Unavailable communications, unparseable input, unknown room or missing key | Explicit rejection counters, connection diagnostics and stale/offline ticks for expected rooms. Completely absent or undecodable bytes cannot identify a trustworthy measurement. | No invented reading or restart. |

Per-room `freshness` and `coverage_degraded` in the local monitor supplement sensor health. The last snapshot can predate an outstanding challenge. Its NORMAL value alone cannot certify coverage. Unresolved critical evidence freezes learning and clearance on subsequent noncritical inputs. The database retains first disposition, repeated count and first/last observation time for each body. A never-confirmed critical may hold review indefinitely. No unreviewed release command, deletion shortcut, actuation or remote publishing is provided.
