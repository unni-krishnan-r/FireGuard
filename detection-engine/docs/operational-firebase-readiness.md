# Batch M | Operational Firestore readiness

**Prepared, disabled and uncommissioned.** The [owner checklist](live-firebase-owner-setup.md) requires approval before provisioning, IAM changes, deployment, sign-in or cloud traffic. No commissioning operation occurred during verification.

## Activation boundary

The [Python adapter](../src/detection_engine/operational.py) uses the installed official Cloud Firestore client and database metadata client. Importing it performs no credential discovery. Existing Gateway, replay and demo entry points never select live transport automatically. A trusted integration must explicitly call `Commission.start(runtime)` with a validated plan. The no-hardware smoke procedure below tests initial access without creating a fake sensor event.

- Use a new SQLite v2 database with an operational [binding](session-binding.md). Add `destination` equal to the exact project ID, slash and regional location ID. Both become part of the frozen registration. Keep the Gateway alias and exact wire room/node mappings. A prior unpinned, synthetic, replay or different-destination checkpoint cannot be repurposed by reopening it. No change to packet format, detection policy or idempotency keys.
- The plan requires `enabled=True`, different same-project sender and reporter identities, one [persistent project ledger](firebase-quota-protection.md), a matching `GOOGLE_CLOUD_PROJECT` and `FIREGUARD_COMMISSION` equal to `PROJECT_ID/LOCATION_ID/DEMO_UUID`. An optional `GCLOUD_PROJECT` must match. Emulator, ambient Firebase config, token, credential-file and alternate-universe overrides are rejected. Clear the commissioning setting when finished. Use a clean process and only trusted SDK configuration.
- The adapter accepts ordinary interactive user ADC and impersonates each service account for 900 seconds. It requests a scoped short-lived token. Never provide an Admin key, imported service-account JSON, pre-impersonated ADC file or copied operator token. The operator's local user ADC still needs OS account protection. Revoke it when access ends.
- Before constructing the data client, the adapter reads `projects/PROJECT_ID/databases/(default)` and checks the full name, exact location, Native mode and Standard edition. Only the default public Google API endpoint is used. A metadata mismatch blocks data access. Metadata verification cannot establish Spark billing status, IAM sufficiency or quota remaining. Verify these in the console.
- The worker creates and verifies the session marker under `environments/operational/streams/{stream}/sessions/{demo_id}`. It creates receipts with their original keys and indexed projections. A server-confirmed create or an exact existing receipt permits acknowledgement. A differing body, checksum or projection is a terminal conflict. Timeouts, missing confirmations, budget holds and permission failures preserve the pending event. RPC deadlines are two seconds with client retries disabled. Credential acquisition can take longer and stays in background threads. A daemon worker exceeding shutdown grace leaves a recoverable row.

## Access matrix for approval

| Principal | Required scope |
|---|---|
| Trusted laptop user | User ADC and `roles/iam.serviceAccountTokenCreator` on the two specific service accounts only. Use a separate trusted provisioning identity for account administration. |
| Sender | Custom permissions `datastore.databases.getMetadata`, `datastore.entities.get`, `datastore.entities.create`. No document update, delete, list, deployment or user administration. |
| Reporter | Sender permissions plus `datastore.entities.update` to set the current status. It may need to establish the session marker before delivery starts. |
| Dashboard reader | Verified Email/Password operator with trusted Auth claims `fireguard_reader=true`, `fireguard_stream` and `fireguard_session`. No Cloud IAM or write permissions. |
| Release administrator | Review project access and tooling prerequisites separately. Limit administrative grants to deployment. Product roles include `roles/firebaserules.admin` and `roles/datastore.indexAdmin`. Auth provisioning and claim assignment require a trusted administrator with user read/update rights. |

Review the official [Firestore IAM method table](https://firebase.google.com/docs/firestore/security/iam), [short-lived credentials](https://docs.cloud.google.com/iam/docs/create-short-lived-credentials-direct) and [custom claims](https://firebase.google.com/docs/auth/admin/custom-claims). The [server SDK bypasses client rules](https://firebase.google.com/docs/firestore/security/get-started). IAM permissions reach beyond a single document. A compromised reporter could update event data and the laptop principal can impersonate both identities. The application constrains the reporter to marker and status requests. Treat the workstation as trusted, use a dedicated project, restrict impersonation, audit access and obtain explicit risk acceptance before activation. If stronger document-level isolation is required, stop commissioning pending a new design.

## Viewer and policy

The operational build requires two matching build-time inputs. `FIREGUARD_VIEWER_ORIGIN` is the exact approved HTTPS origin or `http://127.0.0.1:8443`. `FIREGUARD_VIEWER_JSON` is the public object described below. Keep the source configuration outside Git. Only public web fields belong in the bundle. No arbitrary SDK credentials or private radio data.

```json
{
  "enabled": true,
  "origin": "APPROVED_ORIGIN",
  "projectId": "PROJECT_ID",
  "location": "LOCATION_ID",
  "appId": "PUBLIC_WEB_APP_ID",
  "apiKey": "PUBLIC_WEB_API_KEY",
  "session": {
    "site": "SITE_ALIAS",
    "session": "Presentation name",
    "stream": "16_HEX_CHARACTERS",
    "rooms": ["B1-F1-R1"],
    "binding": {
      "site": "SITE_ALIAS", "environment": "operational", "gateway": "GATEWAY_ALIAS",
      "demo_id": "DEMO_UUID", "acquisition_id": "ACQUISITION_UUID",
      "destination": "PROJECT_ID/LOCATION_ID", "nodes": {"B1-F1-R1": "NODE_ALIAS"}
    }
  }
}
```

Use `fingerprint(encode([binding.source.name, False]))[:16]` from the engine delivery module. The session binding must equal the exact object provisioned for the acquisition. Build with `npm.cmd run build` in the approved shell. Use `?mode=operational` at the approved origin. The ordinary build leaves that route disabled. The dev server ignores commissioning input. The emulator route stays fixed to the demo project and localhost. The operational decoder requires serial provenance, synthetic false, matching stream and acquisition. The web app uses per-session authentication. The production rules require the matching claims, verified email and password provider. Revocation can take until ID token refresh. Revoke sessions and test removal during the pilot.

[firebase.operational.json](../../firebase.operational.json) selects [production rules](../../firestore.operational.rules) and [indexes](../../firestore.indexes.json). All client writes and other environments are denied. Direct reads cover the assigned marker, current status and exact events. Queries require a limit of at most 60. Each events collection composite pairs `sample_room`, `state_room` or `incident` ascending with `at` descending. The unqueried body is exempt. Preserve the default emulator policy for local fixtures. The [emulator does not validate index availability](https://firebase.google.com/docs/emulator-suite/connect_firestore).

## First approved smoke procedure

This is a future procedure, not an automatic service or a new Gateway flag. Use the installed engine environment, an operator-approved unused day or reconciled ledger and a new empty presentation checkpoint. Resolve the constants from the reviewed private configuration. Keep the ledger in an existing private directory. Call `WriteBudget.initialize(LEDGER, PROJECT)` once on the project's first approved setup only. Never add a create-if-missing fallback.

```python
from contextlib import closing
from pathlib import Path
from time import monotonic, sleep
from detection_engine.binding import Binding
from detection_engine.operational import Commission
from detection_engine.quota import WriteBudget
from detection_engine.runtime import Config, Runtime

binding = Binding.parse(Path(REGISTRATION).read_text(encoding="utf8"))
budget = WriteBudget(LEDGER, PROJECT)
plan = Commission(binding, PROJECT, LOCATION, SENDER, REPORTER, budget, enabled=True)
plan.validate()
if Path(CHECKPOINT).exists():
    raise RuntimeError("Smoke requires a fresh checkpoint")
with Runtime(Config(database=Path(CHECKPOINT), continuity=True, binding=binding,
                    telemetry_every=1, outbox_limit=75000)) as rt:
    with closing(plan.event_writer()) as writer:
        writer.ensure_binding()
    worker, publisher = plan.start(rt, attempts=1)
    publisher.poll()
    end = monotonic() + 20
    while not publisher.sent and not publisher.failures and monotonic() < end:
        worker.poll()
        sleep(.1)
    if not publisher.sent or rt.health()["outstanding"]:
        raise RuntimeError("Verify IAM, ledger, empty checkpoint and session marker")
```

Expect one initial marker and one status reservation on an unused session, no event rows and unknown acquisition health. Verify the assigned viewer reads the marker and heartbeat and then masks expired health. Confirm usage and logs. Stop on any mismatch. This smoke procedure deliberately cannot certify sensor acquisition, actual event permissions or real delivery latency. A later separately approved supervised capture must verify event create, retransmission, expiry, restart and recovery using legitimate input. The operational adapter is prepared at the Python API level. The existing serial CLI remains local-only.
