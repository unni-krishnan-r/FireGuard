# ESP1 mounted service and recovery

The instructions below cover **local USB monitoring**. For an approved wireless handoff use the same service isolation and initial inspection, then follow the [H4.22 wireless procedure](H4.22_HANDOFF.md). The wireless procedure leaves both USB sockets disconnected during operation.

**Current hold.** Leave both boards mounted. No USB connection, reset or wiring change is requested now. The last observed floor was 92 before a possible application boot. The next number is unknown. Never infer a reservation from a packet or reuse an approval.

## One-time isolation provision

Use the board's own USB bridge. Keep both ESPs in their original holes and put the disconnects in accessible jumper leads. Use labelled removable headers or a keyed connector and strain relief so USB insertion does not flex the breadboard. A qualified person should verify the exact board pinout and breadboard strips, including split rails and links under the boards. If two pins share an uninterrupted strip, opening a jumper elsewhere cannot isolate that strip. Stop until the connection can be safely isolated.

Do all wiring and continuity checks with the wall supply, distributor and USB disconnected and rails discharged. Never use continuity mode on a powered circuit. Photograph and label each lead before changing it. Map every external connection, including sensor module pull-ups, feedback through signal lines and any other attached serial or programming device. Check the open and closed positions electrically. An unlit LED is insufficient.

| Connection | ESP1 service | Normal local run |
|---|---|---|
| ESP1 VIN/5 V, 3V3 and ground links to breadboard | Open all external connections | Restore original verified connections only |
| ESP1 signal links | Open GPIO27 (DHT), GPIO34 (MQ-2 divided output), GPIO35 (KY-026) and any other attached I/O | Restore original signal paths including divider |
| ESP-M | All external links open, no USB | All breadboard links open, laptop USB only |
| Sensor rails and distributor | Unpowered and disconnected from ESP1 | Original 5 V supply arrangement with ESP1, after gateway ready |
| ESP1 USB | Sole power and data path | Unplugged |

Preserve the sensor-side wiring. Do not bridge 5 V to 3V3, remove the MQ-2 divider, or rely on disconnecting only VIN. Check that neither board can energize the other or a sensor through a remaining connection. The separate ESP-NOW boards need no wired data connection to each other. If the distributor backfeeds, a signal path cannot be interrupted, or the board variant is uncertain, stop. Do not improvise a modified USB cable.

See [Espressif's DevKitC power and boot guidance](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp-dev-kits-en-master-esp32.pdf#page=7) and [TI on powered-off signal paths](https://www.ti.com/content/dam/videos/external-videos/en-us/5/3816841626001/6124496169001.mp4/subassets/npu_mss_overview_0.pdf#page=12). These are reference designs. Software cannot verify the physical isolation.

## After isolation approval

1. Confirm the service column with USB still disconnected. Close all serial clients. Hold BOOT on ESP1 while connecting the laptop data cable, tap and release EN once, then release BOOT. Keep the charger disconnected.
2. In the trusted Windows profile use a private PowerShell window. The first command below changes directory. The second selects the one visible CP210x, asks for explicit isolation confirmation and runs the existing read-only identity, image and floor inspection. No automatic reset or retry.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard'
npm.cmd run monitor -- --inspect-rom mounted
```

3. Record the floor independently. Leave the cable attached in ROM. Stop on a hold, floor below any independent record, unexplained discrepancy or uncertain custody. Obtain separate approval for the exact successor, protected append, local commits and one boot. Only then use the same connection for recovery.

```powershell
npm.cmd run monitor -- --recover-rom mounted
```

4. Use a fresh private viewer passphrase. Confirm isolation and enter the highest independently verified floor. Require the displayed recheck to match the inspection exactly. Approve only the agreed successor via the displayed phrase. Abort on any difference. The receiver rechecks the device and host before recording the approval.
5. Follow the recorded-floor prompt. Disconnect ESP1 USB. With everything unpowered restore the run links. Keep wall power off. Connect the single cable to the electrically isolated ESP-M. Type GATEWAY after identifying it. Windows may assign a different COM number. The launcher waits up to 15 seconds for enumeration and pins that adapter for this session.
6. Only after MainUnit connected, power the ESP1/sensor branch once. The existing five-minute limit from the protected append includes the first proof. Never rush isolation checks to beat it. On timeout stop and reconcile. Verify the approved generation, increasing sequence and partial readings at http://127.0.0.1:8765/?mode=local. No full-sensor or warm-up requirement. Keep ESP1 powered for ordinary same-boot receiver restarts.

## Programming boundary

Use the same isolated service position for a separately approved programming session. The two commands above never flash. Before programming, require a reviewed device-specific image, layout, application-only write range, rollback plan and corresponding new receiver image pin. Verify the registered identity and current image first. Use a reviewed manual-ROM flasher with automatic reset disabled before and after, no erase-all, no NVS or enrollment writes, and readback verification before leaving ROM. A changed binary will fail the present H4.15 image guard. Stop until the new pinned release and migration have been reviewed. Never flash the offline trial fixtures.

## Automatic restart boundary

The installed FG3 receiver can resume its own committed boot and automatically commit the exact supervised successor after a fresh proof. It cannot independently attest a new reservation. The [restart trial](../../firmware/tests/BOOT_TRIAL.md) exercises automatic advancement in isolation, including loss of a pending noncritical proof. Deployment requires an approved firmware and receiver migration, independent durable witness and verified hardware trust support. No commissioning, background advancement or production publication is enabled here.
