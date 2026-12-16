"""Optional Batch K phases inside check_firebase.py --dashboard only."""
from contextlib import closing
from dataclasses import replace
import json
import os
import subprocess
from pathlib import Path
import sys
import time
from detection_engine.binding import Binding

from firebase_admin import auth
from detection_engine.contract import Source
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators, PROJECT
from detection_engine.quota import WriteBudget
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode

SOURCE = Source("mock-serial:batch-k", True)
ROOMS = ("B1-F1-R1", "B1-F1-R2", "B1-F2-R3")


WORK = Path(os.environ["FG_TEST_DB"]).parent
SESSION = json.loads(Path("src/demo-sessions.json").read_text())[0]
BINDING = Binding.parse(json.dumps(SESSION["binding"]))
LEDGER = WORK / "demo-quota.sqlite"


def sdk_client():
    return FirestoreEmulator(SOURCE, binding=BINDING, budget=WriteBudget(LEDGER, PROJECT))


def feed(rt, start, end, gas=320, missing=False):
    for n in range(start, end+1):
        for index, room in enumerate(ROOMS):
            x = (n+index) % 3
            adc = gas if index == 0 and gas != 320 else 320+x
            fields = f"25.{x},55.{x},{adc},{1850+x}"
            if missing and index == 1:
                fields = "nan,nan,-1,-1"
            event, = decode(SOURCE, [f"DATA,{room},{n},{fields}\n".encode()])
            assert event.reading
            rt.process(Input(SOURCE, n*2., event))


def drain(rt, worker, offline=False):
    end = time.monotonic()+25
    while rt.health()["outstanding"] and not worker.paused:
        assert time.monotonic() < end
        worker.poll()
        time.sleep(.01)
    health = rt.health()
    print("Browser fixture", {k: health[k] for k in ("active", "pending", "deferred", "dead")}, flush=True)
    assert not health["dead"]
    if offline:
        assert worker.paused in ("deadline", "unavailable") and health["deferred"]
    else:
        assert not worker.paused and not health["outstanding"]


def check(action):
    (WORK / ("go." + action)).touch()
    end = time.monotonic()+55
    while not (WORK / ("ok." + action)).exists():
        if (WORK / "failed").exists() or time.monotonic() > end:
            raise RuntimeError("browser check failed: " + action)
        time.sleep(.1)


def publish(publisher):
    end = time.monotonic()+21
    sent = publisher.sent
    while publisher.sent == sent:
        assert time.monotonic() < end and not publisher.failures
        publisher.poll()
        time.sleep(.1)


def large(config):
    # Keep this separate from delivery acceptance. Bulk seed actual engine envelopes
    # on the disposable emulator only, leaving every local row untouched.
    started = time.monotonic()
    with Runtime(config) as rt, closing(sdk_client()) as sdk:
        for n in range(61, 5401):
            feed(rt, n, n, 4095 if n % 6 == 0 else 320)
        assert rt.health()["active"] == 1
        count = rt.health()["outstanding"]
        print("Extended v2 fixture", count, "events", flush=True)
        assert 20000 < count < 25000
        sdk.ensure_binding()
        batch = sdk.client.batch()
        for i, (key, body, checksum) in enumerate(rt.store.db.execute(
                "SELECT id,body,checksum FROM pending ORDER BY position"), 1):
            e = json.loads(body)
            data = dict(body=body, checksum=checksum, at=e["at_s"], acquisition_id=BINDING.acquisition_id)
            data["sample_room" if e["kind"] == "telemetry" else "state_room"] = e["room"]
            if e["kind"] == "incident":
                data["incident"] = True
            batch.create(sdk.client.document(sdk.scope+"/events/"+key), data)
            if i % 300 == 0 or i == count:
                batch.commit(timeout=20, retry=None)
                batch = sdk.client.batch()
        assert rt.health()["outstanding"] == count
        print("Bulk fixture elapsed", round(time.monotonic()-started, 2), flush=True)
        check("large")


def main(phase):
    require_emulators()
    config = Config(database=WORK / "dashboard.sqlite", continuity=True, binding=BINDING,
                    telemetry_every=1, outbox_limit=4, settings=Settings(polarity=Polarity.FALLING))
    if phase == "first":
        WriteBudget.initialize(LEDGER, PROJECT)
        with closing(sdk_client()) as sdk:
            assert sdk.stream == SESSION["stream"]
            sdk.ensure_binding()
            with closing(FirestoreEmulator(SOURCE, binding=replace(BINDING, site="Other"))) as other:
                try:
                    other.ensure_binding()
                except ValueError:
                    pass
                else:
                    raise AssertionError("remote session marker mismatch accepted")
            operator = auth.create_user(email="demo@example.invalid", password=os.environ["FG_LOCAL_ACCOUNT"],
                                        app=sdk.app)
            sdk.budget.charge("other")
            sdk.client.document(f"{sdk.scope}/operators/{operator.uid}").create(
                {"operator": True}, timeout=2, retry=None)
        check("login")
    budget = WriteBudget(LEDGER, PROJECT)
    with Runtime(config) as rt:
        if phase == "offline":
            feed(rt, 40, 43)
            assert rt.health()["active"] == 0
            worker = rt.start_delivery(sdk_client, budget=50, rate=60)
            drain(rt, worker, offline=True)
            publisher = rt.start_status(emulator_budget=budget)
            publisher.poll()
            check("expired")
            assert publisher.failures and not rt.failed
        elif phase == "first":
            feed(rt, 1, 35)
            worker = rt.start_delivery(sdk_client, budget=500, rate=60)
            drain(rt, worker)
            publish(rt.start_status(emulator_budget=budget))
            check("normal")
            subprocess.run(["node", "--experimental-strip-types", "detection-engine/tests/session_rules.mjs"],
                           check=True, timeout=15)
            feed(rt, 36, 38, 805, missing=True)
            drain(rt, worker)
            check("watch")
            feed(rt, 39, 39, 4095, missing=True)
            drain(rt, worker)
            check("critical")
            check("reload")
            check("denied")
        else:
            assert phase == "restart" and rt.health()["deferred"] == 10
            publisher = rt.start_status(emulator_budget=budget)
            publish(publisher)
            check("prior")
            worker = rt.start_delivery(sdk_client, budget=150, rate=60)
            drain(rt, worker)
            check("closure")
            feed(rt, 44, 60)
            drain(rt, worker)
            publish(publisher)
            check("recovered")
            with closing(sdk_client()) as sdk:
                receipts = sdk.client.collection(sdk.scope + "/events").limit(300)
                count = sum(1 for _ in receipts.stream(timeout=5, retry=None))
                assert 180 < count < 300
                print("Pre-extension delivered receipts", count, flush=True)
                usage = budget.usage()
                print("Combined budget", usage, flush=True)
                assert usage["marker"] == usage["other"] == 1 and usage["status"] >= 3
                assert sum(usage[k] for k in ("incident","health","severity","telemetry")) >= count
    if phase == "restart":
        large(config)


if __name__ == "__main__":
    main(sys.argv[1])
