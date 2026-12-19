# Final offline release audit

**Scope.** Separate agent reviews examined the operational paths for incident integrity, sensing, references, delivery and quota. A final integration pass compared the current code with the results, reran affected checks and checked the evidence chain. This is an engineering review by automated agents, with no independent human certification.

## Findings that changed the candidate

| Challenge | Finding and corrective action | Recheck |
|---|---|---|
| Delay a signed normal response at every release boundary | A single provisional witness would merely move the split to q6. Retain a durable ID and peak for the first adverse verified successor. Report the protected ID, peak and uncertainty locally. | [q5, q6 and q7](results/incident.json), [state oracle](results/incident_states/state.json) and restart of the owner. The physical q6 and q7 limitations remain. |
| Change local data and recompute an ordinary checksum | A checksum alone could not authenticate unresolved evidence. Bind evidence revisions, aggregate count and review head with keyed seals. Also bind recovery to the checkpoint and verified head. | [Focused damage tests](../../tests/test_phase4_incident.py), [replay](results/recheck/replay.json), [review paths](results/operators.json) and [migration](results/recheck/migration_v5/persistence.json). |
| Read valid temperature alongside invalid humidity | Room firmware could lose the valid sibling before the gateway. Accept each valid channel independently. | [Host checks](../../../firmware/tests/host_checks.cpp), fresh builds and [fault grid](results/recheck/fault_grid/sensors.json). The grid represents backend observations. |
| Advance the unsigned timer past wrap | Gas warm-up could repeat after about 49.7 days. Latch completed warm-up until a true reboot. | Compile-time boundary checks and [both builds](results/firmware.json). Electrical warm-up remains untested. |
| Fill four admitted transition slots from A, fail its head, then queue B critical | Earlier exchange depended on available telemetry. Admit independent transitions by displacing eligible untouched blocked followers. Stop prefetch before an owed deferred sample turn. | [Delivery tests](../../tests/test_phase4_delivery.py) and [mock replay](results/recheck/delivery.json). No progress guarantee when every slot is dead or has been attempted. |

## Transaction review

[Five inherited exits](results/history/crashes.json) span interruption before evidence commit, before checkpoint write, inside transaction, after commit before promotion and after promotion. Uncommitted state restored the earlier cursor. A pre-evidence exit needs upstream replay. The two middle cuts preserved an unresolved advisory. Both postcommit cases recovered the new cursor.

[Nine new process exits](results/recheck/migration_v5/persistence.json) interrupt candidate, guard and first mature reference at three points each. After staging reference or saving the seal but inside SQLite, cursors stayed 4, 5 and 15. After commit before promotion they became 5, 6 and 16, respectively requalifying, guarded and mature. All integrity checks succeeded. Two [review transaction cuts](results/operators.json) and separate admission rollback, failed acknowledgement, SQL abort, lost reply and low-space tests complement these cases. This covers the identified logical commit edges. It cannot establish torn-sector, filesystem power-loss, directory durability or actual flash behavior.

## Residual challenges

- Moving the hidden restart one witness later still falsifies a physical finality claim. A q7 retirement followed by a critical in the new generation can produce a new ID. This is a release failure if identity must span any unobservable interruption.
- A plausible frozen reading can be counted before q10. New policy cannot detect a sensor failure that produces indistinguishable valid input. Unknown or contradicted optical direction still needs independent qualification.
- Matched repeated events fell from 441 to 418. The onset metric penalizes a previous alarm staying active, but the loss is real under that metric. Establish event separation requirements before any operational reliance.
- A daily cap limits attempts, not inbound events. Under overload, dead heads, unavailable owners and disk exhaustion can block timely evidence. Reporter role separation and client rules cannot substitute for verification of actual server permissions.
- Retained secrets and a trusted prior digest are migration assumptions. Reopening a fully rolled-back store cannot prove new history was never written. A previous binary cannot consume the new schema.

## Release control

The [integrity utility](verify_package.py) checks current content, earlier byte preimages, 147 retained artifacts, the model, relative links, charts, all summaries and agreement of repeated results. The previous Phase 3 checker pins operational source bytes and is applicable against its original entry image. Running it directly against updated sources would report intended differences. No historical release manifest was rewritten. See [acceptance](ACCEPTANCE.md) and [risk ownership](RISK_REGISTER.md).
