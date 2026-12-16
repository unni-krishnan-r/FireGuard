# FireGuard | Owner checklist for the first Firebase pilot

**No live project was commissioned during Day 3.** The shipped development build uses localhost emulators. The following steps require explicit approval. Do not provide credentials in chat or commit local settings. This academic demonstration is unsuitable for emergency response.

## Gate 1 — Owner approval for project and data

1. **Create the project.** Use an owner-controlled Google account in the [Firebase console](https://console.firebase.google.com/). Create a dedicated project, record the exact project ID and restrict administrators. Leave optional analytics off unless approved. Never import synthetic or replay records here.
2. **Verify Spark.** Check Usage and billing. Keep the [Spark plan](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) and no linked billing account. Stop if prompted to upgrade or pay. No hosted custom server is needed.
3. **Create the database.** In Firestore Database choose Standard, Native mode, `(default)` and production-mode locked rules. Approve location and retention first. For an India-based college, consider Mumbai `asia-south1` or Delhi `asia-south2` after checking institutional requirements and [available locations](https://firebase.google.com/docs/firestore/locations). Confirm the exact regional ID. Keep the dedicated project free of unrelated data.

## Gate 2 — Owner and controller approval for access and deployment

4. **Authenticate operators.** Enable [Email/Password](https://firebase.google.com/docs/auth/web/password-auth) only. Register individual accounts, verify their emails and review authorized domains. A trusted administrator assigns the three [custom claims](https://firebase.google.com/docs/auth/admin/custom-claims) in the [access matrix](operational-firebase-readiness.md). Refresh the user's token after changes. Sign-in alone grants nothing. Review revocation and session handoff.
5. **Prepare the web app.** [Register a web application](https://firebase.google.com/docs/web/setup) and copy only its public configuration. Approve a site, one Gateway, one to three unique nodes and rooms, new demo and acquisition UUIDs, and a dedicated new checkpoint. Follow the [viewer template](operational-firebase-readiness.md). Set `FIREGUARD_VIEWER_JSON` and `FIREGUARD_VIEWER_ORIGIN` only for the approved build shell. Run `npm.cmd run build`. For an approved local preview run `npm.cmd run preview -- --strictPort` at `http://127.0.0.1:8443`. Leave the operational route unopened until rules and indexes are ready.
6. **Prepare Python access.** Create separate sender and reporter service accounts without downloading any keys. Review the [minimum IAM permissions](operational-firebase-readiness.md) including metadata reads, and enable the required IAM Credentials API only if available within approved terms. Grant impersonation only on those two identities to the trusted operator. Use [local user ADC](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment) with `gcloud auth application-default login` on the trusted laptop. The adapter performs impersonation itself. Do not set `GOOGLE_APPLICATION_CREDENTIALS` or reuse a pre-impersonated file. Use fresh shells with no emulator variables. Keep Python credentials and browser settings separate.
7. **Deploy reviewed policy.** Verify the active administrator and target project, export the prior policy and review all index changes. Re-run the local operational-rules test. Only the authorized release administrator should run the following from the repository root after replacing the placeholder. A deployment can [overwrite console rules](https://firebase.google.com/docs/rules/manage-deploy). Never deploy the ordinary demo configuration. Stop on unplanned deletion prompts.

```powershell
.\node_modules\.bin\firebase.cmd deploy --config firebase.operational.json --only "firestore:rules,firestore:indexes" --project APPROVED_PROJECT_ID
```

Wait for all three indexes to be ready. Review the body exemption and exercise both authorized and denied access, including another session. Confirm that browsers cannot write.

## Gate 3 — Separate approval for initial cloud traffic

8. **Check usage.** Review Firestore Usage and quotas before starting. Verify [current allowances](https://firebase.google.com/docs/firestore/quotas). Use one authoritative [write ledger](firebase-quota-protection.md) across all sessions and one viewer. The 18,000 local cap leaves nominal headroom. It does not measure remaining Firebase quota. With three rooms for three hours, 16,921 local units are planned before incident and other activity. Read consumption is separate. Defer the pilot if previous usage is uncertain.
9. **Run a controlled smoke test.** Confirm only the approved user is signed in. Set `GOOGLE_CLOUD_PROJECT` to the approved ID and `FIREGUARD_COMMISSION` to the exact `PROJECT_ID/LOCATION_ID/DEMO_UUID`. Follow the [empty-checkpoint procedure](operational-firebase-readiness.md). Open `?mode=operational` on the approved build, sign in and verify the marker, expiring status and denied cross-session access. Expect no sensor records. Verify quota usage. Stop, sign out, clear the commissioning environment and close the preview. Remove temporary permissions and revoke temporary ADC when finished. Restore the previous reviewed deny policy if validation fails.

**Further approval is required for physical input and live event delivery.** No automatic upload of earlier checkpoints is supported. Keep unresolved events available for reconciliation. No hardware operation, paid upgrade, service-account key creation or external notification is part of this checklist.
