# Future controller-authorized commissioning

**Disabled by default. No live stage was run.** [live_check.py](live_check.py) is separately executable. [preflight.py](preflight.py) tests helper functions with a fake SDK, temporary ledger and blocked ADC discovery. Neither an offline PASS nor possession of the script grants authority.

## Required control record

1. Obtain explicit approval for one stage, named project and database, region, operator, named Sender and Reporter principals, exact registration digest, new test-only session and acquisition UUIDs, ledger, time window and cleanup owner. Confirm ADC user, impersonation grants, expected quota project, service enablement, current spend, independent backup and inherited roles. Resolve any unexpected path, principal or ambient configuration before starting.
2. Use a trusted workstation and the locked engine environment. Keep all identities, registration, ADC and ledger outside the repository and shared output. Disable SDK debug logging and shell transcription. Never paste a bearer token, ADC contents, service key or private enrollment. Use no credential-file override. Do not run emulators in this process. Check that no other writer can use this session.
3. Reserve a new isolated namespace. The binding uses `site` and `gateway` equal to `commissioning`, `environment` equal to `operational`, `destination` equal to `fireguard-2027/asia-south1`, two distinct canonical UUIDv4 values for `demo_id` and `acquisition_id` and a valid room-to-node mapping with every alias beginning `probe-`. No real room identity or sensor data. Pin the file's exact byte SHA-256 via a separate controller record. Verify the scope is unused including child documents. A missing parent alone cannot establish that.
4. Select the pre-existing single authoritative project ledger. Require a reviewed limit at most 18,000, reserve at least 100 and headroom for the entire probe. Never initialize a fresh ledger to evade prior reservations. If no ledger exists, stop for owner-approved initialization after reconciling existing project usage. The script opens only an existing ledger. Metadata does not debit a write.
5. In an isolated shell set `GOOGLE_CLOUD_PROJECT` to `fireguard-2027`, `FIREGUARD_COMMISSION` to `fireguard-2027/asia-south1/<demo_id>`, `FIREGUARD_APPROVED_SENDER` and `FIREGUARD_APPROVED_REPORTER` to the independently approved emails, `FIREGUARD_PHASE3_PIN` to the approved digest, and `FIREGUARD_PHASE3_APPROVAL` to `<stage>/fireguard-2027/asia-south1/<demo_id>`. GCLOUD_PROJECT must be absent or identical. Avoid all emulator, token and alternate domain overrides. Do not derive approval from untrusted command-line inputs. These gates guard against mistakes. They cannot authenticate the human controlling the workstation.

## Execute only the approved stage

From `detection-engine` with the installed virtual environment, use the separately authorized arguments. This template contains no values for session, ledger, credentials or authorization.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
.\.venv\Scripts\python.exe -B validation/release_phase3/live_check.py --stage $approvedStage --binding $privateRegistration --ledger $approvedLedger --sender $sender --reporter $reporter --approve $controllerConsent
```

- **metadata** selects each impersonated client independently and validates default database name, Native Standard type and region. No document reads or writes. Require exit zero and `metadata_verified`. Stop and submit sanitized results. A second approval is mandatory before probe.
- **probe** requires a new stage-specific authorization after the metadata record is accepted. It repeats metadata validation, checks that marker and runtime/current are absent, creates the exact marker as Sender, verifies it with both principals, then creates an all-unavailable status as Reporter, updates timestamps under a last-update-time precondition and checks readback. Successful path uses two metadata reads, five document gets and three write attempts, plus authentication traffic. Accept only exit zero and `marker_and_unavailable_status_verified`. Never send fabricated telemetry, open an incident, create users, deploy policy or delete data with this procedure.
- Record sanitized stage, UTC interval, result, budget deltas and verification owner in the restricted control record. The probe tests selected permissions. It does not establish absence of broader grants, actual event publishing, index readiness, reader sign-in, rules deployment or FG3 capability.

## Stop and rollback

A failure, assertion, timeout, interrupted process, conflicting document, unexpected charge or inconsistent readback stops the operation. Treat any unacknowledged RPC as potentially committed. Do not retry automatically. Retain the ledger, authorization record and exact session identity. Under separate read authorization inspect only the reserved paths and reconcile against the ledger. A nonempty path blocks another probe. A new session requires fresh approval.

End the isolated process and clear commissioning variables. Leave capture/export disabled. No production configuration should have changed. If cleanup is approved separately, the designated administrator must verify the exact test scope, marker and document versions and absence of unrelated descendants. Preserve a restricted audit copy, remove only the verified test status first and its parent marker last with version preconditions, and verify absence. Stop on any mismatch. Parent deletion does not clean subcollections. No recursive delete, IAM changes, automated cleanup or ledger refund. Prefer documented retention if scope cannot be established, particularly with delete protection and PITR disabled.
