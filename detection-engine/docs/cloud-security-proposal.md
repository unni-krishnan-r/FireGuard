# Cloud security proposal | Academic demonstrations

16 December 2026 · Design only. Neither tested nor deployed.
The prototype is experimental. It must not be presented as a certified
emergency service. All external notifications remain disabled.

## Trust and separation

- Use a dedicated synthetic development environment and a separate physical
  demonstration project if later approved. Replay locally in a demo-prefixed
  emulator project. Never select a project from incoming telemetry. Pin a
  project allowlist, expected lane and registry revision at startup. Stop
  cloud writes on any mismatch, missing identity or ambiguous old notice.
  A recording can be synthetic=false and still be replay. No production
  resource fallback in a test profile.
- The trusted laptop runs the sole registered writer for its site. Require
  reviewed device assignments and explicit operator supervision. The room
  label, local stream digest and ADC readings are not authentication.
  Restrict physical access and keep checkpoints and recordings in an
  access-controlled local directory. Never upload raw device logs, serial
  port names, private building information, credentials or participant data.
- Use a small set of pre-created, verified [email/password identities](https://firebase.google.com/docs/auth/web/password-auth).
  No public enrollment through the app. Registration alone grants no access.
  A separate trusted administrator assigns [custom claims](https://firebase.google.com/docs/auth/admin/custom-claims)
  for viewer role, site and lane. Refresh tokens after changing access,
  test revocation and sign out after each session. Claims can remain in old
  tokens until expiration or refresh. Use session-only browser authentication
  and memory-only data cache on shared presentation machines.

## Illustrative Firestore Rules

Review-only sketch for one physical demo project. One viewer is authorized
for all rooms and retained sessions of its assigned site. If that is too
broad, require a session grant before rollout. Set the expected lane at
deployment for each separate project. The site document must contain only
reviewed display-safe registry fields. All envelopes visible to the UI must
also be display-safe. Reads return whole documents.

~~~text
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    function viewer(site) {
      return request.auth != null
        && request.auth.token.email_verified == true
        && request.auth.token.fgRole == 'viewer'
        && request.auth.token.fgSite == site
        && request.auth.token.fgLane == 'physical-demo';
    }
    match /sites/{site} {
      allow get: if viewer(site);
      match /sessions/{sid}/markers/{marker} {
        allow get: if viewer(site);
        allow list: if viewer(site) && request.query.limit <= 2;
      }
      match /sessions/{sid}/rooms/{room}/{stream}/{key} {
        allow get: if viewer(site) && stream in ['samples', 'events'];
        allow list: if viewer(site) && stream in ['samples', 'events']
                    && request.query.limit <= 30;
      }
    }
    match /{path=**} {
      allow read, write: if false;
    }
  }
}
~~~

No web client can create, update or delete events, mapping, conflict records
or lifecycle state. Rules are additive. A broad permissive rule elsewhere
would undo this restriction. [Queries must be authorized as a whole](https://firebase.google.com/docs/firestore/security/rules-query).
Use exact site paths and bounded limits. Query limits do not rate-limit
repeated requests. Monitor usage and disable compromised accounts. The
dashboard's simulation login cannot grant a Firebase role.

## Privileged writer and secrets

[Server SDKs bypass Firestore Rules](https://firebase.google.com/docs/firestore/security/get-started).
Apply [Firestore IAM](https://firebase.google.com/docs/firestore/security/iam)
separately. Prefer local [Application Default Credentials with service account impersonation](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment)
on the approved host where permitted. Keep the principal and impersonation
grant narrowly scoped. Prefer short-lived credentials. Do not distribute a
long-lived JSON key. Deny use on untrusted student laptops. If secure server
credentials are unavailable, demonstrate offline.

- Proposed writer permissions to validate are datastore.entities.create for
  creates with exists=false, datastore.entities.get for direct receipt and
  mapping reads, and datastore.databases.get for transaction begin/rollback.
  Validate exact SDK calls in a separate approved environment. Avoid list,
  update, delete, IAM management, account management and notification rights.
  Never grant project Owner or Editor to the sender.
- IAM database access is broader than individual document paths. Even a
  create-only server can introduce bogus new documents. Use a dedicated
  database/project, restrict its principal, verify the approved mapping,
  allow only preselected sites and validate input in the sender. Keep the
  administrative registry editor and retention reviewer separate. Require
  an independently verified registration snapshot before trusting a new
  mapping. Treat a compromised writer as a project compromise. Isolate it,
  revoke credentials and reconcile against local evidence.
- Never place service-account files, refresh tokens, private signing keys
  or push credentials in Git, firmware, React assets, Vite-exposed variables,
  logs, test reports or the shared release bundle. Portable configuration
  contains only public project identifiers and sanitized site settings.
- Preserve exact bytes for retries. Keep a private conflict record and local
  dead row. No automatic reset, overwrite or deletion. Review retention with
  the owner before exports or cleanup. No unauthorized messages or replay
  from old captures to physical-demo listeners.

## Notification boundary and testing

Show a visible academic-demo label and distinguish stale, replay, unknown
and disconnected states. No calls to emergency services, SMS, email or push.
For any future approved [FCM experiment](https://firebase.google.com/docs/cloud-messaging/web/get-started),
use a separate test project, explicitly consented endpoints, synthetic
content, opt-out, deduplication, expiry and a kill switch. A delivery receipt
does not establish awareness or incident resolution.

Use [Rules unit testing](https://firebase.google.com/docs/firestore/security/test-rules-emulator)
with Auth and Firestore emulators in a demo-only project. Require denial for
anonymous, unverified, unassigned, wrong-site and wrong-lane clients, broad
queries, conflict access and every browser mutation. Verify limits, allowed
reads, sign-out, expired claims and replay isolation. Independently check IAM
create/get, forbidden overwrite/delete and inability to administer identities
after separate authorization. Emulator results cannot establish cloud IAM,
quota enforcement, durable remote service behavior or push delivery.
