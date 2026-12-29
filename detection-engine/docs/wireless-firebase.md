# FireGuard wireless gateway

**29 December 2026 · H5.1 progress.** The [operational viewer](https://fireguard-2027.web.app/?mode=operational) is deployed. The existing project, scoped rules and account permissions were verified. Four private device builds and 118 focused checks passed. The pilot publishes routine readings every 20 seconds and transitions immediately. Physical reception remains unverified. Resume at the [H5.1 clock hold](H5.1_PILOT.md) before any hardware work. The [H4.22 handoff](H4.22_HANDOFF.md) and earlier setup below remain background.

**26 December update.** The [H4.15 site policy](H4.15_SECURE_GENERATION_RECOVERY_REPORT.md#local-and-wireless-authority) fences commissioned startup after local recovery. Historical boot records cannot authorize another advance. Keep production services off during local acceptance.

**Automatic-channel release, 23 December 2026.** The existing project is `fireguard-2027`. Firestore Native Standard is in Mumbai (`asia-south1`). The default RTDB is `https://fireguard-2027-default-rtdb.asia-southeast1.firebasedatabase.app`. Do not repeat provisioning.

The RTDB API and instance are active. Original rules and the scoped production policies are preserved under the private directory in `wireless-rules-01`. Both services retain default denial. The hosted policies additionally pin the authorized room and acquisition or stream and session, so do not overwrite them with the broader templates. Anonymous RTDB access returned 401. All three Firestore query indexes are READY. Both service account impersonation checks returned 200 for Firestore metadata. No project data was erased and billing was not enabled.

On this machine, Firebase web settings and TLS roots have been staged privately. Run the owner-only setup below if the interactive window closed before completion. Choose existing sign-in for previously created accounts. Keep passwords and verification links out of chat.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard'
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\private_wireless_setup.py
```

The utility needs three owner-controlled verified Firebase email accounts and private Wi-Fi settings. Role grants, deployment and activation are separate steps. Stop the old serial monitor before deployment. Use one receiver per acquisition.

## Day 3 startup on the authorized laptop

After private staging and gateway deployment, open PowerShell at `D:\rep\FireGuard` and run `npm.cmd run start:wireless`. Supply the **Engine** password in the private window. This launcher checks the existing Viewer binding and shared ledger, sets the project and commission for the child process only and runs the same receiver. Use only one receiver. To stop it, press Ctrl+C. A reservation mismatch requires independent reconciliation before retrying. Never substitute a generation observed in the relay.

In another terminal, run `npm.cmd run dashboard:firebase` if the dashboard is closed. Use the **Viewer** login and choose **Reconnect** after the first session is published.

On 23 December 2026 in India, initial setup fell on 22 December Pacific time. The project refused the Monitoring API usage query without billing. The private shared ledger therefore reserves every slot on **22 December Pacific** under `unreconciled_hold`. These reservations represent unknown prior usage. They do not indicate 18,000 actual writes. RTDB acquisition and local SQLite processing can proceed during the hold. A running receiver waits until at least 00:10 Pacific (13:40 India) on the next day before opening Firestore workers. The existing daily cap and 100-slot priority reserve still apply. Do not recreate the ledger. The dashboard can show no live session while delivery is held.

## Manual startup with preconfigured environment

In PowerShell at `D:\rep\FireGuard`, with the approved interactive ADC account and the existing project authorization environment, run

```powershell
npm.cmd run monitor:firebase
```

Enter the dedicated **engine** Firebase Auth password in the hidden prompt. The terminal reports the relay connection separately from verified measurements. No USB device is opened. Leave the Python process running. In a second PowerShell window at the same location run

```powershell
npm.cmd run dashboard:firebase
```

Sign in at [the operational dashboard](http://127.0.0.1:8443/?mode=operational) with the assigned **viewer** account. Check room B1-F1-R101, the last verified time, source label, current runtime status, health and severity. The chart supports temperature, humidity and both raw ADC channels. Alerts are on-screen only. A missing channel, expired status or outage does not indicate safety. Stop each process with Ctrl+C.

For the optional **USB fallback**, stop the wireless receiver and use the same approved plan and checkpoint. Keep the dashboard running when Firebase remains reachable.

```powershell
$plan = Join-Path $env:LOCALAPPDATA 'FireGuard\private\commission.json'
npm.cmd run monitor -- --commission $plan
```

This mode processes the signed serial exchange locally and keeps undelivered results in SQLite during a network outage. Stop it before restarting the wireless receiver. The older standalone `npm.cmd run monitor` mode uses the separate unpinned local database and does not upload its backlog. Never mix databases or run concurrent challenge clients.

## What must be configured once

1. **Radio** — Use a configured 2.4 GHz WPA2-Personal or compatible network. Leave router channel selection automatic. MainUnit associates without a channel or BSSID pin and reads the active primary channel. Both peers follow their own current channel. Room1 needs its registered gateway address and existing enrollment pin only. Changing buildings to a different SSID or password requires updating the gateway credentials.
2. **Project** — Obtain explicit approval before configuring any production resource. Use the existing project's default Realtime Database (RTDB) instance and default Firestore Native Standard database. RTDB is an additional service if not already enabled. Choose a nearby region and verify pilot quotas. Supported RTDB host forms are `PROJECT-default-rtdb.REGION.firebasedatabase.app`, `PROJECT-default-rtdb.firebaseio.com` and legacy `PROJECT.firebaseio.com`. Keep the Firestore location separate. Never supply a URL with a path, port, query or credentials.
3. **Local settings** — Under the same trusted Windows account as the existing enrollment, place `wireless.json` and a reviewed CA-only `firebase-roots.pem` in `%LOCALAPPDATA%\FireGuard\private`. The PEM must cover the current trust chains of identitytoolkit.googleapis.com and the RTDB host. Do not disable TLS verification. The JSON fields below are placeholders. Use the existing shared project write ledger, operator impersonation setup and [commissioning controls](operational-firebase-readiness.md). Set enabled only for the approved plan.

```json
{
  "enabled": true,
  "project": "PROJECT_ID",
  "location": "FIRESTORE_LOCATION",
  "relay": "PROJECT_ID-default-rtdb.REGION.firebasedatabase.app",
  "app_id": "PUBLIC_FIREBASE_WEB_APP_ID",
  "api_key": "PUBLIC_FIREBASE_WEB_API_KEY",
  "sender": "EVENT_WRITER_SERVICE_ACCOUNT_EMAIL",
  "reporter": "STATUS_WRITER_SERVICE_ACCOUNT_EMAIL",
  "ledger": "ABSOLUTE_PATH_TO_EXISTING_PROJECT_QUOTA_SQLITE",
  "gateway_email": "DEDICATED_GATEWAY_ACCOUNT_EMAIL",
  "engine_email": "DEDICATED_ENGINE_ACCOUNT_EMAIL"
}
```

4. **Prepare** — Run `npm.cmd run prepare:firebase`. Enter SSID, Wi-Fi password and dedicated **gateway** password locally. The helper verifies the existing plan and registry and stages the new MainUnit sources outside Git. It produces commission.json, engine.json, viewer.json and claims.json in the private folder. It refuses conflicting files. No production calls or uploads are made. Keep the entire build directory private. Source, intermediate artifacts and the gateway binary contain the Wi-Fi and limited gateway credentials. The gateway never receives the FG3 key or an Admin key. Protect physical access to the ESP32. Revoke the dedicated account and rotate network credentials if it is compromised.
5. **Production access, only after approval** — Use three separate verified password accounts. Apply the corresponding claims from claims.json to the gateway, engine and viewer individually via the trusted project administrator. Existing unrelated claims must be preserved. Never give gateway or engine accounts the viewer grant or use an operator account on ESP-M. Review [the candidate RTDB rules](../../database.fg3.rules.json) for integration under `/fg3`. They grant each account only its assigned room, acquisition and direction. Check for inherited grants on ancestors. Do not overwrite existing rules, expose other paths or blindly deploy the emulator config. Firestore operational rules and indexes remain unchanged. The viewer needs a matching grant for the newly scoped stream. Keep the approved project, destination, acquisition and identities consistent.
6. **Build, then separately authorize deployment** — Use the following offline compile recipe in PowerShell. Use a new private build directory. The staged folder contains only the gateway. Never use the generated fixture image on hardware.

```powershell
Set-Location -LiteralPath 'D:\rep\FireGuard'
$private = Join-Path $env:LOCALAPPDATA 'FireGuard\private'
$cli = Join-Path $env:LOCALAPPDATA 'Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
$build = Join-Path $private 'wireless-build'
$shared = (Resolve-Path 'firmware\libraries\FireGuardCommon').Path
$target = 'esp32:esp32:esp32:FlashSize=4M,PartitionScheme=default,DebugLevel=none,EraseFlash=none'
& $cli compile --config-file detection-engine/generated/d03f-offline/offline.yaml --fqbn $target --library $shared --build-property 'compiler.c.elf.extra_flags=-Wl,--wrap=nvs_flash_init' --build-path $build "$private\MainUnit"
```

Require successful compilation, matching app0 partition maps and both initArduino calls to the NVS guard in each ELF. Deploy both applications only after authorization. The new Room1 discovery exchange requires the updated MainUnit. Do not upload a merged image or InitialEnroll. Verify station identities, NVS, protected flash ranges and the current generation independently before restarting Room1.

7. **Launch controls** — Use the previously authorized `GOOGLE_CLOUD_PROJECT` and `FIREGUARD_COMMISSION` (project/location/demo UUID) and clean application-default credentials as required by Commission. Keep Firebase emulator variables unset. Preserve the independent generation record. A missing or mismatched first reservation, changed generation after restart, unresolved critical evidence or clock hold requires reconciliation before accepting coverage. The launcher never guesses a generation from an unverified upload. The commissioned checkpoint and elapsed origin remain under the existing private working directory. No migration or resetting of earlier receiver histories is automatic.

## Channel discovery and recovery

Room1 probes its registered ESP-M on the channels permitted by its driver (within 1–13). Each 13-byte FGC? probe carries the locally selected channel and a fresh eight-byte nonce. The gateway answers FGC! on that channel only for registered MACs, with one overwrite slot per peer and an 80 ms response limit. Replies must match the configured gateway, nonce, physical channel and 180 ms window. These are unauthenticated radio hints. A nearby attacker spoofing a peer can disrupt availability. A hint cannot modify registration, become a reading, authorize a proof or change generation state.

One attempt per loop allows sampling to continue every two seconds. A full unsuccessful sweep rests five seconds. While synchronized the node checks every three seconds, retries after 750 ms on misses and resumes discovery after three unanswered attempts. Wi-Fi joins have a 12-second timeout and a 15-second cooldown after failure. USB routing remains active while the internet is unavailable, subject to radio interruptions during association. Run only one challenge client. Check the actual channel in the gateway heartbeat and require verified FG3 receipts for coverage.

The private auto-channel-01 folder contains separate MainUnit and Room1 sources and build directories. For Room1 use the same compiler and linker settings, with the installed DHT_sensor_library and Adafruit_Unified_Sensor libraries. The older gateway-only preparation recipe does not produce a Room1 build. Keep the existing enrollment pin and registry in the private sketches.

## Transport and limitations

The original Arduino code connected to Wi-Fi but had no Firebase client. The update reuses Arduino Wi-Fi, the ESP-IDF HTTPS client and the existing queue/peer checks. Network work runs outside the ESP-NOW callback. Firebase [password sign-in](https://firebase.google.com/docs/reference/rest/auth) supplies short-lived [ID tokens](https://firebase.google.com/docs/database/rest/auth). ESP-M requires time synchronization before verified TLS. The engine uses [RTDB streaming](https://firebase.google.com/docs/database/rest/retrieve-data) for incoming frames. The gateway uses one reusable TLS connection for relay reads and writes.

| RTDB path under `/fg3/{acquisition_id}/{room}` | Writer | Reader | Content |
|---|---|---|---|
| up | ESP-M | Python | Latest DATA3 signed sample or proof |
| ask | Python | ESP-M | Latest ASK3 authenticated challenge |

A fresh frame must pass the registered source, room, ordering, generation, authentication and challenge checks. ESP-M routes a request only when its reference matches the latest sample. The engine still requires proof within **one second**. High latency can prevent verification. The RTDB slots are transient, not a sensor archive. Reconnect snapshots are skipped. Offline frames cannot be verified later after ESP1 advances to the next sample. During a complete outage without USB, the engine can report missing coverage but cannot receive new readings. Confirmed decisions are sealed in SQLite before the existing workers synchronize to Firestore. Firestore delivery resumes on transient recovery within its configured budgets. No raw proof or gateway password goes to the dashboard.

Use this for a bounded pilot. A two-second sample interval can generate 43,200 telemetry events per day before transitions and status. The existing 18,000-write default ceiling can therefore stop publishing before a day elapses. RTDB download traffic and repeated challenge reads consume separate quota. Review those costs before continuous operation.

## Targeted verification

- Arduino ESP32 core 3.3.0 compiled the wireless branch with disposable settings. 1,065,535 of 1,310,720 application bytes. 45,752 bytes of static RAM. Both Arduino startup calls targeted the NVS guard. Real credential size, TLS heap use, radio coexistence and hosted latency await deployment.
- `detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_relay.py` exercises local Firebase Auth and RTDB rules with disposable identities. It checks forbidden writes, unverified accounts, wrong rooms, stale snapshots, interruption, fresh challenge recovery, SQLite reopening and mocked Firestore receipt delivery. It also checks project fencing and private configuration generation.
- The TypeScript viewer and targeted commissioning tests cover the new Firebase and USB provenance labels and rejection of an incompatible registration. No real sensor results are asserted.
