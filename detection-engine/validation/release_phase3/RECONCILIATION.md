# Local critical evidence review

## What the replay establishes

[All 480 histories](results/history/replay.json) contain 21,721 critical arrivals, 18,300 distinct bodies and 15,012 critical confirmations. Every arrival contributed to an occurrence count. The [timeline join](classify.py) matched the unresolved SQL body set on each reopen, including 293 occurrences of 250 distinct bodies. The original evidence was never opened for writing.

![Unresolved bodies by arrival time](results/evidence.svg)

| First unresolved delivery | Bodies | Later verified cursor beyond it | No later cursor |
|---|---:|---:|---:|
| Same generation, already superseded | 189 | 188 | 1 |
| Retired generation on delivery | 21 | 21 | 0 |
| Beyond the 96-tick trace | 40 | 0 | 40 |
| Total | 250 | 209 | 41 |

246 first entered as pending and four as superseded. 241 were ahead of prior **arrivals** and nine behind. Nineteen of the 21 retired bodies were advancing under the old ordering test. Delivery and acquisition ticks differ in every case. A compliant simulated node supplied no matching current reply. The tail has no observed future ground truth. This is expected protocol ambiguity compounded by an absent Phase 2 disposition workflow. The records alone cannot establish false alarms. A later cursor supports chronology only. **Zero of these 250 were dismissed or reconciled.**

## State and authority

- A confirmed signed critical sample enters detection. In the same verified commit its own body becomes verified and the first cause remains available. A readable critical with insufficient proof is journaled immediately. Older authenticated duplicates and historical samples remain historical without becoming current hazards.
- The local owner pins 2–16 distinct Ed25519 public keys at checkpoint creation using `--review-roster`. Omission disables all review. The context binds the installation, acquisition, room enrollment, monitored configuration, policy, model pin and roster. Changing these fails reopen. Trusted administration must verify key provenance, possession and separate human custody. Protect the host and roster via OS controls. There is no self-enrollment request.
- A signed acknowledgement records investigation and keeps the hold. A different authorized signer may disposition a pending or superseded authenticated body only when the same room has a strictly later durable verified coordinate, the original revision is unchanged and no current challenge is outstanding. The signer attests to an external site check or incident correlation. Invalid authentication, legacy, storage, conflict and clock-fault evidence remains held. Pending without a later verified sample stays held.
- The journal stores the canonical signed request, position, local wall time in ns, later verified witness for reconciliation, and hash of the preceding chain and row. A count, receiver epoch and journal head are checked on reopen together with signatures. A unique request ID and revision/action constraint serialize dispositions inside BEGIN IMMEDIATE. Exact replay returns the same receipt. Changed content, stale revisions and racing decisions are refused. An identical critical body received again updates occurrence count and revision, making a prior manual disposition insufficient. Replaying an old receipt cannot release this new hold.
- Raw evidence retains its unresolved bit after a manual historical disposition. The effective count excludes only the matching reconciled revision. Use `store.unresolved` or the interface, never a sum of raw flags. Acknowledgements and dispositions never issue a detector event, directly close an incident, train the model or command a device. Other holds remain independent. The active incident test needed four further eligible readings after review.
- Exclusive SQLite ownership and signed actions are the trust boundary. Local hashes detect ordinary damage. They cannot prevent privileged host replacement, full snapshot rollback, reviewer collusion or fictitious supporting documents. The support digest is an attestation pointer. External evidence retention and manual verification are essential. No remote audit anchoring exists.

## Local interface and signing contract

`RestartRuntime.health()` reports per-room state, awaiting proof, unresolved count, aggregate degradation and review availability. `review_cards(room, after)` returns up to 50 ordered records. Cards exclude raw frames and key material. A trusted custodian correlates each body ID to restricted source evidence. `review(payload)` returns the durable receipt. The gateway's existing local command also supports a dedicated offline branch.

For a **stopped existing v4** acquisition with continuity, the exact original configuration, an approved roster and independent safety coverage, use this syntax from the engine environment. It is a template only. The OFFLINE sentinel and review-only switch together bypass discovery and the serial loop. Opening the store reserves a receiver epoch.

```powershell
python -m detection_engine live --review-only --port OFFLINE --continuity --source $gateway --room $room --db $checkpoint --binding $registration --restart-keys $privateMap --review-roster $publicRoster
```

Repeat `--room` for each registered room and include the original optical, telemetry, mode and policy arguments. Use `--review-after` for paging and `--review-request` for one signed JSON file. A successful response contains the receipt and updated counts. Do not stop an active safety monitor solely for this procedure. The owner API can accept a signed request between inputs on its owning thread. There is no remote listener, private signing utility or automatic bulk action.

Roster JSON maps short lower-case aliases to distinct 64-character lower-case hex public keys. Sign exactly the following fields without `signature` using [Ed25519](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/). Encode with `delivery.encode` in UTF-8 and prefix ASCII `FireGuard FG3 review v1` followed by one zero byte. Append the 128-hex signature as the final logical field. Duplicate or extra fields are invalid.

| Fields | Contract |
|---|---|
| `context`, `room`, `evidence`, `revision` | Copy the same current card verbatim. |
| `actor`, `request` | Pinned alias and unique nonzero 64-hex request identifier. Reuse only for an exact retry. |
| `action`, `reason` | `ack` with `investigating` or `reconcile` with `site_checked` or `incident_correlated`. |
| `support` | Nonzero SHA-256 hex of the separately protected investigation note or supporting record. Never embed free text or credentials. |
| `ack` | Empty for acknowledgement. For disposition copy the acknowledged card's request ID. |

Test-only known signing vectors are public and must never be enrolled. Production operator enrollment, revocation, retention, key rotation and independent signer tooling require controller approval. Keep v3 offline and intact. No automatic upgrade, reset or import is provided. Any existing active or unresolved v3 session requires a separately tested copy migration and continuity review before cutover. [Rollback](RISK_REGISTER.md) preserves both versions.

The dashboard currently consumes remote v1 status and registered event receipts. FG3 blocks export. Adding review data or writes would require a new privacy, identity, schema, quota and authorization contract. No dashboard reconciliation was added.
