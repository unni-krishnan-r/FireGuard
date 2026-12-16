# FireGuard engineering policy | Reuse first

16 December 2026 · Applies across the project. The owner has limited operation
to on-demand academic demonstrations in one to three physical rooms.
No always-on subscription, independent API server or production alarm service
is required. Existing features below describe the inspected repository. Service
choices are recommendations pending approval.

## How to decide

1. State the smallest observable outcome and failure behavior. Check the
   repository, standard library and official SDKs before adding software.
2. Prefer an existing working component when it meets that outcome. Consider
   credential handling, offline behavior, quota resets, idle reactivation,
   export, classroom portability, dependency size and removal cost.
3. Keep original engineering where the project has domain-specific decisions.
   Use thin adapters for provider boundaries. Document the missing capability,
   test it with synthetic data and show how to revert before adding infrastructure.
4. Require review before any account, service dependency, deployment, billing,
   schema, security or lifecycle change. A free trial is not a free operating plan.

## Repository audit

| Area and evidence | Keep | Reduce or defer |
|---|---|---|
| Gateway, stream, contract and continuity in [the Python package](../src/detection_engine/) | pySerial, bounded framing, DATA validation, missing-value semantics and sequence tracking | Use native SDK transport. Do not build another serial stack, retry daemon or generic protocol. Firmware source remains missing. |
| Baseline, features, fusion, monitor and advisory | Custom multi-sensor evidence, incident authority and offline replay are the research contribution | Keep rule decisions local. The experimental forest never clears incidents. Avoid hosted inference. |
| [Runtime](../src/detection_engine/runtime.py), [delivery](../src/detection_engine/delivery.py), recording and monitor | Python sqlite3, single-owner WAL checkpoints, integrity checks, local JSONL, logging, psutil and bounded recovery | Do not expose a database file over a network. Retain C01 mock as a test double. Use managed conditional creates and transactions for cloud receipts. |
| [Project metadata](../pyproject.toml) and [lock](../requirements.lock) | pytest, NumPy, pandas, joblib and optional research dependencies | scikit-learn is listed but its native extension previously encountered a Windows policy block. Preserve the proven portable model path. Re-evaluate established training libraries only with reproducibility and policy approval. |
| [UI dependencies](../../package.json) and [dashboard](../../src/dashboard.tsx) | React 19, TypeScript, Vite, Tailwind, Radix, Lucide and Recharts. Retain room layout editor and charts. | [App](../../src/App.tsx) has simulated sign-in, timers, incidents and notification preferences. Keep a clearly separate practice mode. Replace simulated identity and data sources in connected mode with Auth and SDK listeners. No hand-built login, socket server or duplicated live thresholds. |
| [Location model](../../src/monitoring.ts) | Existing building, floor, room, Gateway and RoomNode relationships | Replace fixed demo assignments in connected mode with one reviewed registry. Never infer hardware identity from room text. |
| [Tests](../tests/) and [lab tools](../tools/) | pytest fixtures, replay, outage tests, release verification and the isolated Batch B reference | Avoid promoting test receivers to a backend. Use emulators for supported services and provider-specific rules tests. No frontend test script currently exists. |

The existing dashboard simulator and mock receiver are useful offline. The
maintenance risk is converting their simulated login, duplicate alert logic
or temporary storage into a second operational implementation. No working
component needs removal for this proposal.

## Other service decisions

| Need | Proposed choice and activation condition |
|---|---|
| Push | In-app demonstration banner by default. [FCM web](https://firebase.google.com/docs/cloud-messaging/web/get-started) only for a later opt-in test with HTTPS, service worker, allowlisted endpoints and separate authorization. |
| Email and SMS | Leave disabled. If a later exercise requires delivery, evaluate an existing campus mail relay or a provider such as Twilio using test facilities. No live recipients, delivery guarantees or free SMS assumed. |
| Hosting | Local static build for portability. Optional [Firebase Hosting](https://firebase.google.com/docs/hosting/usage-quotas-pricing) for the React build. Avoid a runtime server for static assets. |
| Error monitoring and logging | Existing structured Python logs, psutil counters and a redacted browser error summary. Consider Sentry only if remote diagnostics become necessary and privacy review permits. Avoid publishing raw serial data. |
| Automated tests | pytest and TypeScript checks first. Later add [Firebase Emulator Suite](https://firebase.google.com/docs/emulator-suite), rules-unit-testing and a single Playwright demonstration smoke test after dependency approval. |
| CI/CD | Keep manual local release verification. If collaboration warrants automation, use GitHub Actions for synthetic Python and TypeScript checks on review, with read-only repository permissions and no cloud deploy credentials. Check runner entitlements first. |
| Configuration | Existing typed Settings, local per-run settings and a small versioned room registry. Use OS-managed credentials separately. No remote feature flags for detection thresholds. |
| Visualization and ML | Retain Recharts and the offline evaluation pipeline. No managed BI subscription, model serving cluster or additional cloud ML platform. |

See the [comparison](managed-service-evaluation.md), [load model](cloud-cost-analysis.md)
and [integration proposal](firebase-integration-proposal.md).
