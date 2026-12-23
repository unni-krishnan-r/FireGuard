# FG3 initial enrollment and NVS preservation

This is a supervised first-enrollment path for **one ESP1**. C3-B validation used
synthetic inputs only. No device is cleared for use by an offline build or test.

## Storage and boot contract

Keep the default partition table and the existing `fireguard3` namespace.
Changing the partition map on an unidentified board risks overlap with existing
data. Arduino ESP32 3.3.0 also looks up the **first** data/NVS partition without
checking its label in `esp32-hal-misc.c` lines 294–300. Adding a second partition
alone would leave that recovery branch enabled.

All three applications require the project linker option
`-Wl,--wrap=nvs_flash_init`. The wrapper calls the original initializer and
latches any failure for the boot. It returns only `ESP_OK` or `ESP_FAIL`.
Consequently neither `ESP_ERR_NVS_NO_FREE_PAGES` nor
`ESP_ERR_NVS_NEW_VERSION_FOUND` can trigger Arduino's format-and-retry branch.
Setup checks the successful latch before radio or enrollment. The explicit
reference to `__real_nvs_flash_init` makes builds without wrapping fail to link
on the verified toolchain. The installed core is unchanged.

The guard covers this Arduino startup branch. It does not make flash read-only,
change ESP-IDF's internal recovery or garbage collection, prevent flash wear,
detect a restored coherent snapshot across boots, or protect against other
images, external erasure or physical compromise. Validate the actual core,
bootloader, flash layout, storage protections and recovery behavior separately.
Any change of toolchain or startup code requires renewed inspection.

| Blob | Required contents |
|---|---|
| `auth` | Unique nonzero 32-byte node credential matching the approved build fingerprint |
| `floor` | Little-endian uint64 generation followed by its bitwise inverse |
| `complete` | One byte equal to 1, written last after both readbacks |

A prior two-blob record without the marker is preserved and held for reviewed
recovery. There is no automatic migration. RoomProof rechecks the station,
gateway, room, completion marker, key fingerprint, floor and inverse at each
reservation. It commits, closes, reopens and verifies the next generation
before signing. On failure it clears its active credential and epoch. No
authenticated data or proof is available from a failed reservation.

## Before any powered work

1. Obtain coordinator sign-off for identity inspection, electrical review,
   power, fixture, firmware deployment, credential transfer and NVS writes
   separately. Resolve the unexplained ESP1 sound and obtain documented
   supervisor clearance for wiring, supply and sensor voltages. Keep loads
   disconnected and ESP1 unpowered pending clearance. Isolate the historical
   gateway from its configured network.
2. Confirm both station MACs from approved records or separately authorized
   inspection. Confirm hardware revisions, flash layout, target mapping and
   safe recovery. Secure independent backups of images, host enrollment,
   checkpoint, incident history and the highest trusted reservation. Do not
   treat an absent namespace or a missing checkpoint as evidence of a new unit.
3. Reconcile the highest trusted generation with the independent ledger.
   Both floor arguments are mandatory unsigned decimal values. The approved
   floor must cover the trusted minimum and leave room to increment. Zero
   needs explicit new-device evidence and approval. Never guess an unknown
   floor. An operator-supplied minimum is not a hardware anti-rollback counter.
4. Use a restricted, offline workspace outside version control. Confirm unique
   credential assignment against the owner's inventory across acquisitions.
   The tool checks the current enrollment only. It cannot establish past reuse.
   Protect the original input, staged JSON, station identifiers, digest, build
   directory and resulting images. Disable recording, shell tracing and
   unprotected dumps. No secret belongs in source, a console or a command line.

## Offline preparation and build

Use the [C3-A procedure](prepare_fg3.md) for the approved plan and enrollment.
The original enrollment and the staged copy must be separate files. Run from
`detection-engine`. Example paths below refer to a disposable synthetic C3-A
bundle in an existing private directory. The numbers are test values only.

```powershell
$inputs = @('--plan', "$work\plan.json", '--enrollment', "$work\input.json",
            '--bundle', "$work\bundle", '--trusted-minimum', '41', '--approved-floor', '42')
.\.venv\Scripts\python.exe -B tools\prepare_initial.py @inputs
.\.venv\Scripts\python.exe -B tools\prepare_initial.py @inputs --authorize-initial --output "$work\pin"
```

An operational write additionally requires `--authorize-operational`. Approval
flags are explicit acknowledgements. Verify the operator and authorization
independently. The CLI only prepares a fresh private `EnrollmentPin.h` and
`READY`. The pin contains the station, gateway, room, approved floor pair and
SHA-256 fingerprint of the credential. The tool rechecks both C3-A headers,
the plan, binding and both enrollment files. A digest cannot prove the origin
or entropy of the credential.

Stage fresh, access-controlled sketch copies outside Git. Include the same
approved pin in InitialEnroll and Room1. Copy only the appropriate C3-A
`LocalConfig.h` into Room1 and MainUnit. Never place enrollment JSON in a
sketch directory. Confirm all inputs against the approved records. With
`$cli`, `$libs`, `$shared` pointing to the installed Arduino CLI, the Arduino
libraries folder and the repository's FireGuardCommon library, run the
following for each staged sketch. Use a private offline CLI configuration
with update notifications disabled.

```powershell
$fqbn = 'esp32:esp32:esp32:FlashSize=4M,PartitionScheme=default,DebugLevel=none,EraseFlash=none'
foreach ($name in 'InitialEnroll','Room1','MainUnit') {
    & $cli compile --config-file "$work\offline.yaml" --fqbn $fqbn --library $shared --libraries $libs --warnings all --jobs 4 --build-property 'compiler.c.elf.extra_flags=-Wl,--wrap=nvs_flash_init' --build-path "$work\build-$name" "$work\$name"
    if ($LASTEXITCODE) { throw 'Offline build failed' }
}
```

The FQBN is a compile target only. Check every ELF with
`xtensa-esp32-elf-objdump -d --disassemble=initArduino`. Both calls must
target `__wrap_nvs_flash_init`. Inspect the wrapper and confirm the real
initializer is retained. The original erase branch remains in the core
binary. Reject any unguarded call or unexpected startup path. Verify that
Room1 and MainUnit contain no enrollment interface.

## Authorized deployment order

1. Stage the matching host binding and enrollment with local-only continuity
   and preserve authoritative history. Install and verify the guarded gateway
   receiver before enabling the room producer. Keep real dispatch disabled.
2. Only after separate approval install the temporary InitialEnroll application
   on the confirmed ESP1 using the reviewed application-only procedure.
   Preserve the partition table and NVS. Do not use merged images or an
   erase-before-upload operation. Verify no fallback image can reintroduce
   unsafe startup or provisioning.
3. Use only a trusted, physically isolated, non-recording binary fixture at
   115200 baud with bounded reads and writes. The transfer is **plaintext**.
   Neither the greeting nor the MAC authenticates the transport. Verify the
   recipient and control the complete link before releasing any key. If this
   cannot be established, stop. No CLI serial adapter is provided.
4. The fixture owner can invoke `prepare_initial.transfer_once` with an
   already secured fixture implementing `readline()` and `write(buffer)`,
   the same plan, bundle, enrollment and pin directory paths, both floor
   strings and explicit authorization booleans. The helper validates the
   inputs again, expects exactly `FG3 WAIT` with CRLF, then sends a single
   binary frame consisting of ASCII `FG3I` and the raw 32-byte credential.
   No newline follows. The sketch uses a five-second stream timeout. It
   checks the target and namespace before requesting data and again before
   writing. It verifies each commit through a fresh handle. Only `FG3 STORED`
   with CRLF completes the attempt. All other outcomes require a hold.
   The helper clears its mutable frame. Python, OS and UART buffers may
   retain copies. Protect the host and fixture accordingly.
5. After confirmed completion and separate release, replace the temporary
   application with guarded Room1. Confirm no bootable provisioning image
   remains. Room1 has no credential writer. Observe the first verified
   generation strictly above the approved floor, authenticated challenge
   responses, correct room and sensor ingestion. Reconcile the ledger and
   checkpoint before accepting coverage.

## Recovery and holds

Stop on initialization, identity, input, storage, transfer or verification
failure. Keep the evidence private. Do not retry blindly, format, replace
credentials, manufacture a completion marker, roll back a checkpoint or lower
the generation. Any existing namespace, even an empty one, blocks initial
enrollment. A lost final acknowledgement may mean a complete record already
exists. An earlier interruption may leave only the namespace, floor or key.
Quarantine either outcome until independently reconciled. Preserve the
highest reservation even if its packet was never observed. A missing,
inconsistent, exhausted or older record requires a separately approved
recovery procedure. This utility provides no recovery write path.
