"""Interactive and automated H4.17 exercise. Only disposable loopback Firebase."""
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import time

from firebase_admin import auth
from detection_engine.delivery import encode, fingerprint, VERSION
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators
from fg3_checks import BIND, SESSION, wait_for
from test_restart import KEYS, ROOMS, R, config, send, wire


def provision(sdk, control):
    if sdk.stream != SESSION["stream"] or not BIND.source.synthetic:
        raise ValueError("wrong drill session")
    sdk.ensure_binding()
    participants = {}
    for role in ("user", "officer"):
        user = auth.create_user(email=role+"@example.invalid", app=sdk.app,
                                password=os.environ["FG_DRILL_"+role.upper()])
        participants[role] = user.uid
        sdk.client.document(sdk.scope+"/operators/"+user.uid).create({"operator": True})
    control.create(dict(participants, stage="ready", room=R, incident=None))


def synchronize(sdk, control, transition):
    """Project only an accepted engine receipt. Client stamps survive retries."""
    sdk.guard()
    key = fingerprint(encode([VERSION, [BIND.source.name, True, R], "incident", transition.transition_id]))
    receipt = sdk.client.document(sdk.scope+"/events/"+key).get(timeout=3).to_dict()
    event = json.loads(receipt["body"])
    payload = event["payload"]
    incident = transition.incident_id
    if (receipt["checksum"] != fingerprint(receipt["body"]) or not receipt["incident"]
            or receipt["acquisition_id"] != BIND.acquisition_id or event["room"] != R
            or event["synthetic"] is not True or event["idempotency_key"] != key
            or payload["incident_id"] != incident or payload["action"] != transition.action
            or payload["severity"] != transition.severity or payload["fg3"]["verified_ms"] <= 0):
        raise ValueError("unexpected drill receipt")
    alert = sdk.client.document(sdk.scope+"/drillAlerts/"+incident)
    previous = alert.get(timeout=3).to_dict()
    if previous and previous["at"] >= transition.at_s:
        return
    batch = sdk.client.batch()
    verified = payload["fg3"]["verified_ms"]
    if transition.action == "open" and not previous:
        batch.create(alert, dict(room=R, synthetic=True, opened=verified, at=transition.at_s,
                                 severity=payload["severity"], resolved=None,
                                 userDelivered=None, officerDelivered=None,
                                 userAcknowledged=None, officerAcknowledged=None))
        batch.update(control, dict(stage="active", incident=incident))
    elif transition.action == "close":
        batch.update(alert, dict(resolved=verified, at=transition.at_s))
        batch.update(control, dict(stage="recovering"))
    else:
        batch.update(alert, dict(severity=payload["severity"], at=transition.at_s))
    batch.commit(timeout=3)


def simulate(rt, n, hot):
    # One threatened room, one partial DHT/warm-up, one invalid gas channel.
    delta = n % 4
    first = send(rt, wire(1, n, R, t=66 if hot else 26+delta/10, h=53+delta,
                          g=310+delta, o=1850+delta), 2*n)
    send(rt, wire(1, n, ROOMS[1], t=float("nan"), h=float("nan"), g=-1, o=1810+delta), 2*n)
    send(rt, wire(1, n, ROOMS[2], g=4096, o=1820+delta), 2*n)
    return first.transition


def verify(sdk, rt):
    alerts = list(sdk.client.collection(sdk.scope+"/drillAlerts").stream())
    if len(alerts) != 1 or rt.health()["active"] or rt.health()["outstanding"]:
        raise RuntimeError("unexpected final state")
    data = alerts[0].to_dict()
    if not (data["opened"] < data["resolved"] and data["severity"] == "CRITICAL"
            and all(data[r+"Delivered"] <= data[r+"Acknowledged"] for r in ("user", "officer"))):
        raise RuntimeError("missing notification receipts")
    print("PASS: one simulated incident, two app deliveries, two acknowledgements, engine closure.", flush=True)


def main():
    require_emulators()
    if not __debug__ or os.environ["FG_EMULATOR_SCENARIO"] not in ("--drill", "--check-drill"):
        raise RuntimeError("use the isolated launcher with assertions enabled")
    automated = os.environ["FG_EMULATOR_SCENARIO"] == "--check-drill"
    work = Path(os.environ["FG_TEST_DB"]).parent
    cfg = replace(config(work/"drill.sqlite"), binding=BIND)
    with closing(FirestoreEmulator(BIND.source, binding=BIND)) as sdk, FG3EmulatorRuntime(cfg, KEYS) as rt:
        control = sdk.client.document(sdk.scope+"/drill/current")
        provision(sdk, control)
        if not automated:
            print(f"15-minute drill ready at http://127.0.0.1:{int(os.environ['FG_DRILL_PORT'])}/?mode=emulator&session=fg3&drill=1", flush=True)
        print("Synthetic only. Sign in as user@example.invalid and officer@example.invalid in separate tabs.", flush=True)
        worker, publisher = rt.start_emulator(attempts=5000, rate=60)
        for n in range(1, 61 if automated else 451):
            started = time.monotonic()
            state = control.get(timeout=3).to_dict()
            transition = simulate(rt, n, state["stage"] in ("requested", "active"))
            wait_for(lambda: not rt.health()["outstanding"], worker.poll)
            if rt.health()["dead"] or worker.paused:
                raise RuntimeError("drill delivery failed")
            if transition and transition.action in ("open", "escalate", "close"):
                synchronize(sdk, control, transition)
                print("Simulated", R, transition.action, transition.incident_id, flush=True)
                if automated:
                    synchronize(sdk, control, transition)  # duplicate delivery
                    if transition.action == "open":
                        subprocess.run(["node", "detection-engine/tests/drill_rules.mjs"], check=True, timeout=15)
            elif state["stage"] == "recovering" and not rt.health()["freshness"][R]["guarded_incident"]:
                control.update(dict(stage="ready"))
            publisher.poll()
            if automated:
                if n == 1:
                    (work/"go.drill").touch()
                if (work/"failed").exists():
                    raise RuntimeError("browser check failed")
                if all((work/("ok."+role)).exists() for role in ("user", "officer")):
                    return verify(sdk, rt)
            time.sleep(max(0, started+2-time.monotonic()))
        if automated:
            raise TimeoutError("drill did not finish")


if __name__ == "__main__":
    main()
