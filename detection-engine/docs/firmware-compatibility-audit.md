# Original firmware compatibility audit | D3-T08

16 December 2026 · Source inspection and sanitized offline compilation.
No physical test. No original modifications. Treat both originals and
all captured serial diagnostics as sensitive. Do not publish or stage them.

## Provenance

Paths relative to detection-engine. Both original SHA-256 values matched
Batch E before and after the build. Arduino compiled separate sanitized
copies only. See [build evidence](firmware-build-verification.md).

| Original | SHA-256 |
|---|---|
| `secrets/firmware-originals/Room1/Room1.ino` | `07ea7a6722462d92f7b8a99d11f069a15e2e6f4591796c50de36ea3a560774ad` |
| `secrets/firmware-originals/main_unit.ino/main_unit.ino.ino` | `431ebd85f1dcebf02f15ecfc634cf0e9c20590958502fca8a95dc573b40d95e0` |

## Native packet and board compatibility

Room1 lines 72–83 and Main Unit lines 29–40 declare matching Reading
structures and assert 40 bytes. Additional compiler assertions passed
on both sanitized ESP32 Dev Module targets. Alignment is four bytes.

| Field | Type | Offset | Bytes | Meaning |
|---|---|---:|---:|---|
| room | char[16] | 0 | 16 | NUL-terminated room text |
| seq | uint32_t | 16 | 4 | Increment before acquisition |
| temp | float | 20 | 4 | Celsius or NaN |
| hum | float | 24 | 4 | Relative humidity percent or NaN |
| gas | int | 28 | 4 | Raw MQ-2 ADC or -1 |
| flame | int | 32 | 4 | Raw optical ADC or -1 |
| ms | uint32_t | 36 | 4 | Node millis after sensor reads |

No implicit padding gaps for this ABI. Transfer uses raw native bytes and
memcpy. There is no explicit binary version, byte-order conversion or
cross-platform serialization. The two verified compiler targets agree.
Other board families and toolchains require their own checks. The source
uses classic ESP32 APIs. Room1 selects GPIO27 for DHT22, 34 and 35 for
analog inputs, and optional digital GPIO32. Build success does not verify
the physical wiring, voltages or electrical clearance.

## Compatibility matrix and outstanding risks

| Area | Evidence from original sketches | Python comparison or finding |
|---|---|---|
| Timing | Room1 34, 469–497 uses unsigned elapsed millis and a 2,000 ms schedule. Sensor reading and printing occur before send. | Nominal match. Delays and skipped sends are possible. No catch-up or absolute acquisition UTC. |
| Radio interface | Both use station mode with sleep disabled. Room1 registers one nonzero configured unencrypted peer. Only a zero-address check is made. | The actual receiver assignment cannot be established from the source alone. Python cannot observe link authentication or peer configuration. |
| Channel | Room1 sets a fixed channel. Main Unit fallback constant matches it (both compile-time channel 1). Main Unit otherwise follows its Wi-Fi association and monitors channel changes. | An associated or reconnected Gateway on another channel can lose the node. Fallback setter result is unchecked. No channel coordination or automatic node retuning is evident. Actual network settings were not inspected. |
| Callback | Main Unit 66–86 uses the receive-info callback for IDF 5+ and legacy address signature otherwise. Under the installed 5.5 family, registration compiled. | Room1 has no completion callback. Successful esp_now_send submission does not confirm Gateway receipt. Python sees only forwarded lines. |
| Sender validation | Main Unit 50–84 checks exact length, copies the structure and forces a final NUL. Both callback variants ignore sender metadata. | No sender allowlist, device-to-room binding, payload authentication or measurement validation at the Gateway. A valid label alone cannot prove device origin. |
| Queue | Main Unit 284 allocates 20 Reading slots. Callback uses xQueueSend with zero wait and ignores its return. Loop receives one item per call with up to 100 ms wait and emits verbose diagnostics. | Full queue can silently drop readings. Sequence gaps are only indirect evidence. The queue has no loss counter. Local SQLite cannot recover radio or pre-serial loss. |
| Startup | Station setup, Wi-Fi connection wait up to 15 s, fallback radio channel, status output, queue creation, ESP-NOW init and callback registration. | Expect debug and empty lines before telemetry. Wi-Fi success is independent of ESP-NOW readiness. Startup can delay data. |
| Recovery | Main Unit auto-reconnect plus 15 s Wi-Fi retry. Queue allocation, ESP-NOW init and callback errors return from setup. The loop continues but does not retry these failed initialization steps. | A running Gateway may still be unable to receive. Room1 retries radio initialization every five seconds for a configured address and resets on selected submission errors. No per-frame retransmission guarantee. |
| Serial | Both begin at 115200 and print the same DATA format. Main Unit prints gas before flame in CSV even if its debug block presents them differently. | [Gateway](../src/detection_engine/gateway.py) defaults to 115200. [Framer](../src/detection_engine/stream.py) accepts LF or CRLF and splits chunks. Either sketch can produce identical DATA text. Verify the source independently. |
| Device identity | Room1 uses a fixed, grammar-compatible room string. snprintf truncates overlong values. Gateway only terminates the field. Gateway label, sender address and node milliseconds do not enter CSV. | [Decoder](../src/detection_engine/contract.py) requires uppercase Bdigits-Fdigits-Rdigits within 15 bytes. Local source and room index history. Device ID, boot ID, uptime and acquisition UTC remain unknown. Register distinct rooms before any multi-node exercise. |
| Sequence | Room1 starts at zero, increments before each read, including when radio submission fails. First sequence is 1, unsigned wrap produces 0, reboot resets to 1. | [Continuity](../src/detection_engine/continuity.py) handles modulo rollover, duplicate, gap and late fill. A return to 1 can be possible_restart, a recent duplicate or ambiguous rollover. No boot evidence. The monitor ignores duplicate/out-of-order/late-fill readings and resets baseline on possible_restart. |
| DHT22 | Room1 114–136 initializes both values to NaN. Either NaN or out-of-range input rejects both. Valid inclusive ranges are −40 to 80 °C and 0 to 100% RH. Disabled DHT also yields a missing pair. | One decimal per channel. Python accepts case-insensitive nan, flags asymmetric pairs and marks out-of-range values invalid. Actual target printf spelling of NaN requires a later capture. |
| MQ-2 | 600,000 ms warm-up measured from sensor initialization. Disabled or warming emits -1. Configured 12-bit raw analog average of ten readings with 2 ms spacing and integer division. | -1 maps to unavailable, 0–4095 remain readings. Time alone does not establish calibration or gas concentration. Warm-up cannot be inferred reliably from sequence. |
| Flame | Same ADC averaging, -1 when disabled. Digital input disabled by default and excluded from packet. No optical polarity decision in the wire format. | Live Gateway defaults to unknown polarity. Falling polarity in offline tests is synthetic. Do not infer flame presence from a raw count or switch live polarity without calibration. |
| Diagnostics | Gateway status prints private network and device details. A room's human-readable diagnostics are separate from DATA. | Do not share raw serial screenshots or boot logs. Normal diagnostic lines become diagnostic events. Lines resembling DATA with bad grammar are rejected. |

### Wire evidence and tests

Both format strings (Room1 374, Main Unit 251) use

~~~text
DATA,%s,%lu,%.1f,%.1f,%d,%d\n
~~~

The seven tokens are prefix, room, sequence, temperature, humidity, MQ-2 and
flame. The host timestamps receipt. Debug or diagnostic lines do not advance
the accepted sequence. Python treats signed infinities and invalid ranges
as invalid measurements. A valid sibling may still contribute to the
existing critical evaluation. No threshold or sensor semantics changed.

[Isolated examples](../tests/fixtures/firmware_serial.json) and
[15 decoder tests](../tests/test_firmware_serial.py) cover normal values,
missing pairs, warm-up, disabled sensors, boundary values, invalid fields,
wrong token count, fragmentation, interleaved debug text, two room histories,
rollover, duplicate, skipped positions and a possible reboot. The mixed stream
combines diagnostics from both source formats and deliberate synthetic
variations. It is not a physical transcript. All 15 passed in 0.03 s.

## Standalone Main Unit procedure for later review only

No operation during Batch F. Continue the existing hardware hold until
separate authorization and qualified clearance. The available Main Unit
can be checked without a RoomNode using its existing diagnostics. No
diagnostic firmware or synthetic sensor injection is needed.

1. Before any approved session confirm the physical board, currently installed
   firmware provenance and permitted network environment. Keep the verified
   offline copies out of the upload workflow. If the installed image is
   unknown or would contact an unapproved network, stop for owner review.
2. Isolate the lab from active RoomNodes and keep FireGuard capture,
   dashboard routing, Firebase, notifications and all external recipients
   disconnected. Use a supervised, private Arduino IDE Serial Monitor
   session at 115200 only under that later authorization.
3. Observe initialization in order. Record only redacted status categories
   and relative timing. Expect connection success or fallback, then the
   ESP-NOW initialized, Gateway ready and waiting messages. Distinguish
   a Wi-Fi failure from an ESP-NOW initialization failure.
4. With no sender, expect no operational DATA. An unexpected record, queue
   allocation failure, callback/init error, repeated reset or abnormal
   behavior ends the check. Preserve redacted evidence and refer it for
   review. Do not inject synthetic traffic onto that port.
5. Close the monitor and document the final supervised state. Run synthetic
   decoder tests separately on the laptop. A successful standalone check
   establishes startup diagnostics only. It cannot verify radio reception,
   sender validation, channel agreement, queue capacity or actual sensors.
