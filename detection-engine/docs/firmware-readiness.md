# Gateway and RoomNode readiness | 15 December 2026

**Physical work and PCB fabrication remain on hold.** This software candidate
was exercised only with mocks. It establishes no electrical clearance, sensor
calibration, wireless reliability or safety certification.

## Evidence and compatibility assumptions

The repository's [audited ingestion contract](contract.md), 22 telemetry
fixtures, decoder and simulator are the available references. No original
RoomNode or Gateway sketch or C++ firmware source was found in this workspace.
The actual binaries, build configuration, board revisions and ESP-NOW radio
behavior could not be independently verified. Recheck against the controlled
firmware originals before integration.

The RoomNode is the expected sensor sampler and ESP-NOW sender. The Gateway
is the expected receiver and serial formatter. The audit describes a native
Reading structure expected to be 40 bytes. Verify identical sender/receiver
field order, widths, packing, target ABI, message length, peer registration,
channel and SDK callback compatibility. Python consumes text only.

The expected Gateway output is 115200 baud, nominal RoomNode acquisition
every two seconds. The seven fields are DATA,room,seq,temp,hum,gas,flame.
Frames use LF or CRLF. A room such as B1-F1-R101 must match uppercase
B[0-9]+-F[0-9]+-R[0-9]+ within 15 bytes. Sequence is an unsigned 32-bit
counter. Temperature and relative humidity are printed with one fractional
digit, with nan for unavailable readings. Raw ADC counts span 0 through
4095, with -1 for unavailable. Zero is not missing. The simulator's warm-up
assumptions and printed NaN spelling need confirmation. No calibrated gas
concentration or optical polarity can be inferred here.

No authenticated identity, boot identifier, acquisition timestamp, uptime,
cause of missing data or wireless loss counters reach this text contract.
Local host timestamps approximate ingestion. Delayed, duplicate and
restarted sequences can be ambiguous.

## Approval gates and subsequent supervised checks

### Blockers before any powered work

- [ ] A qualified supervisor records electrical and design clearance.
- [ ] Explain and resolve the previously unexplained RoomNode sound. Keep
      the affected unit on hold pending documented review.
- [ ] Verify supply suitability and board wiring against reviewed drawings
      and the actual parts' specifications.
- [ ] Verify sensor outputs and ADC input voltages against the actual board
      limits under the approved procedure. No electrical assumptions here.
- [ ] Confirm original firmware hashes, hardware revisions, library versions,
      peer and channel configuration, room mapping and recovery plan.
- [ ] Obtain approval for the supervised procedure, stop conditions, data
      handling and equipment isolation. Keep PCB fabrication on hold until
      separate electrical and design sign-off.

### Software ready offline

- [x] Bounded framing, quality flags, deduplication, loss ticks and fallback.
- [x] Single selected reader, finite reconnects, local checkpoints and outbox.
- [x] Session template, integrity check, separate labels and timed replay.
- [x] Mock-only integration and provisional Member 2 examples.

### Hardware-dependent evidence still required after approval

- [ ] Correlate the Gateway with its actual COM identity. Exclude competing
      readers and confirm the real serial settings.
- [ ] Capture supervised single-node serial output including diagnostics,
      warm-up, missing sentinels, line endings and actual cadence.
- [ ] Verify the intended RoomNode and Gateway communicate and confirm the
      room ID against the physical assignment register.
- [ ] Compare live Python ingestion with the approved independent capture.
      Inspect quality, recording seal, replay decisions and timestamps.
- [ ] Verify actual disconnect, reconnect, restart and active incident
      retention using only approved supervised procedures.
- [ ] When available, verify multiple distinct nodes, sequencing, capacity,
      channel sharing and per-room separation.
- [ ] Document module-specific calibration references, uncertainty,
      environmental limitations and optical response before interpreting
      measurements. Review evidence before any further detection claims.

## Prioritized firmware backlog for joint review

1. **P0, before powered integration.** Recover and hash the exact firmware
   baseline. Resolve electrical and sound concerns. Verify native packet
   compatibility and reject unexpected lengths. Keep diagnostic output
   separate from DATA and free of secrets.
2. **P1, before a physical training corpus.** Propose a versioned frame
   carrying stable node/Gateway identity, boot epoch, uptime, acquisition
   time basis, sequence, warm-up and per-channel quality. These additions,
   changed units or changed sentinels require coordinated sender, Gateway,
   parser, fixture and Member 2 migration. Keep seven-field DATA unchanged.
3. **P2, before scale tests.** Review explicit binary serialization, message
   versioning, error counters, queue visibility, drop attribution and device
   registration. Changes to the ESP-NOW packet require a coordinated radio
   rollout even if text output is unchanged. Add captured golden frames and
   dual-version tests before retiring a previous contract.

No firmware was changed, compiled, uploaded or operated.
