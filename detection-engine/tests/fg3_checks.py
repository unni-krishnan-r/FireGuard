"""Disposable FG3 fixture invoked only through tools/check_firebase.py."""
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from firebase_admin import auth
from detection_engine.binding import Binding
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators
from test_restart import KEYS, R, ROOMS, SRC, config, item, send, tick, wire


REGISTRY = json.loads((Path(__file__).resolve().parents[2]/"src/demo-sessions.json").read_bytes())
SESSION, = [s for s in REGISTRY if s.get("fg3")]
BIND = Binding.parse(json.dumps(SESSION["binding"]))


def wait_for(predicate, poll, timeout=25):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise TimeoutError("FG3 fixture timed out")
        poll()
        time.sleep(.02)


def check(work, action):
    (work / ("go." + action)).touch()
    def poll():
        if (work / "failed").exists():
            raise RuntimeError("browser failed at " + action)
    wait_for(lambda: (work / ("ok." + action)).exists(), poll, 55)


def provision():
    with closing(FirestoreEmulator(BIND.source, binding=BIND)) as sdk:
        assert sdk.stream == SESSION["stream"] and BIND.source == SRC
        sdk.ensure_binding()
        user = auth.create_user(email="demo@example.invalid", password=os.environ["FG_LOCAL_ACCOUNT"],
                                app=sdk.app)
        sdk.client.document(sdk.scope + "/operators/" + user.uid).create(
            {"operator": True}, timeout=2, retry=None)


def feed(rt, n, *, zero_gas=False):
    stage = (n-1) % 24
    for i, room in enumerate(ROOMS):
        variation = (n+i) % 4
        gas = 310 + variation
        if i == 0 and stage < 3:
            gas = 805
        if i == 1 and stage in (3, 4):
            gas = -1
        if i == 2 and zero_gas:
            gas = 0
        temp = 66 if i == 0 and stage == 3 else 26 + variation/10
        send(rt, wire(1, n, room, t=temp, h=53+variation/10, g=gas, o=1850+variation), 2*n)


def demo(rt):
    print("Synthetic FG3 for five minutes. Open http://127.0.0.1:8443/?mode=emulator&session=fg3 "
          "and use demo@example.invalid with the disposable password.", flush=True)
    for n in range(1, 151):
        feed(rt, n)
        if n == 1:
            worker, publisher = rt.start_emulator(attempts=2000, rate=30)
        end = time.monotonic()+2
        while time.monotonic() < end:
            worker.poll()
            publisher.poll()
            time.sleep(.05)


def main(phase):
    require_emulators()
    work = Path(os.environ["FG_TEST_DB"]).parent
    cfg = replace(config(work/"fg3.sqlite"), binding=BIND)
    if phase == "offline":
        # Restart at the confirmation boundary while Firestore is down. All
        # intermediate decisions will be in the browser's sample window.
        with FG3EmulatorRuntime(cfg, KEYS) as rt:
            assert rt.health()["active"] == 1
            for n in range(5, 9):
                send(rt, wire(1, n, g=310+n), 2*n)
            assert rt.health()["freshness"][R]["recovery"] == "provisional"
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        if phase == "first":
            provision()
            if os.environ["FG_EMULATOR_SCENARIO"] == "--fg3-demo":
                return demo(rt)
            check(work, "login")
            for n in range(1, 5):
                feed(rt, n, zero_gas=n == 4)
            rt.process(item(wire(1, 4, t=66), 9))
            assert not rt.requests() and rt.health()["active"] == 1
            # Lose an ACK after remote create. The worker must read back an exact duplicate.
            row = rt.store.db.execute("SELECT body FROM pending ORDER BY position LIMIT 1").fetchone()
            with closing(FirestoreEmulator(BIND.source, binding=BIND)) as sdk:
                assert sdk.send(json.loads(row[0])).accepted and sdk.status == "created"
        elif phase == "offline":
            assert rt.health()["active"] == 1
            assert rt.health()["freshness"][R]["recovery"] == "requalifying"
            for n in range(9, 14):
                send(rt, wire(1, n, g=310+n), 2*n)
            tick(rt, 28, ROOMS[1])
            tick(rt, 28, ROOMS[2])
            assert rt.counts["close"] == 1
            count = rt.health()["outstanding"]
            worker, _ = rt.start_emulator(attempts=20)
            wait_for(lambda: worker.paused in ("deadline", "unavailable"), worker.poll)
            assert rt.health()["outstanding"] == count
            print("Offline closure retained with", count, "pending receipts", flush=True)
            return
        else:
            assert phase == "restart" and rt.health()["outstanding"] and not rt.health()["active"]
        worker, publisher = rt.start_emulator(attempts=200, rate=60)
        wait_for(lambda: not rt.health()["outstanding"], worker.poll)
        wait_for(lambda: publisher.sent, publisher.poll)
        assert not rt.health()["dead"]
        if phase == "first":
            check(work, "fg3Active")
            subprocess.run(["node", "--experimental-strip-types", "detection-engine/tests/session_rules.mjs"],
                           check=True, timeout=20)
            return
        with closing(FirestoreEmulator(BIND.source, binding=BIND)) as sdk:
            docs = list(sdk.client.collection(sdk.scope+"/events").stream(timeout=5, retry=None))
            events = [json.loads(doc.get("body")) for doc in docs]
            assert all(m["synthetic"] and m["idempotency_key"] == d.id for m, d in zip(events, docs))
            samples = [m for m in events if m["kind"] == "telemetry"]
            assert len(samples) == 21 and {m["room"] for m in samples} == set(ROOMS)
            incidents = sorted((m for m in events if m["kind"] == "incident"), key=lambda m: m["at_s"])
            assert [m["payload"]["action"] for m in incidents] == ["open", "escalate", "close"]
            assert {m["room"] for m in incidents} == {R}
            assert len({m["payload"]["incident_id"] for m in incidents}) == 1
            held = [m for m in samples if m["payload"]["fg3"]["recovery"] == "requalifying"]
            assert sorted(m["payload"]["sequence"] for m in held) == [9, 10, 11]
            assert all(m["room"] == R and m["payload"]["fg3"]["severity"] == "CRITICAL"
                       and m["payload"]["fg3"]["incident"] == incidents[0]["payload"]["incident_id"]
                       for m in held)
            print("Verified", len(events), "unique receipts and one incident across restart", flush=True)
        check(work, "fg3Closure")


if __name__ == "__main__":
    main(sys.argv[1])
