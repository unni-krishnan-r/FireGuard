"""Run only via check_relay.py with disposable loopback Auth and Realtime Database."""
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import secrets
import sys
import time

import firebase_admin
from firebase_admin import auth
from google.auth.credentials import AnonymousCredentials
import pytest

from detection_engine import firebase_relay as bridge
from detection_engine.fg3_receipts import CommissionedRuntime
from detection_engine.boot_trial import Trial
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from test_boot_trial import offer, readback
from test_restart import send
from test_restart import BIND, KEYS, R, config, reply, wire
from test_commission import BINDING, plan, sdk, safe
from test_background import until

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from room_monitor import consume
from prepare_wireless import documents, literal

PROJECT = "demo-fireguard-local"
DB = "http://127.0.0.1:9000"
LOGIN = "http://127.0.0.1:9099/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
B = replace(BIND, nodes=BIND.nodes[:1], environment="operational",
            destination=BINDING.destination, relay="fg-example-default-rtdb.firebaseio.com")


def test_firebase_roundtrip(tmp_path, monkeypatch, sdk):
    assert os.getenv("FIREBASE_DATABASE_EMULATOR_HOST") == "127.0.0.1:9000"
    assert os.getenv("FG_RELAY_CHECK") == PROJECT
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    monkeypatch.setattr(bridge, "AUTH", LOGIN)
    application = firebase_admin.initialize_app(AnonymousCredentials(), {"projectId":PROJECT})
    password = secrets.token_urlsafe(28)
    for role in ("engine", "gateway", "unverified", "legacy"):
        user = auth.create_user(email=role+"@example.invalid", email_verified=role!="unverified",
                                password=password, app=application)
        auth.set_custom_user_claims(user.uid, dict(fg3_role="gateway" if role in ("unverified","legacy") else role,
                                    fg4_enabled=role!="legacy",
                                    fg3_room=R, fg3_acquisition=B.acquisition_id), app=application)
    firebase_admin.delete_app(application)
    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST")
    monkeypatch.delenv("FIREBASE_DATABASE_EMULATOR_HOST")  # Only the mocked Firestore worker follows.
    monkeypatch.setenv("FIREGUARD_COMMISSION", B.destination+"/"+B.demo_id)
    cfg = replace(config(tmp_path/"receiver.sqlite"), binding=B)
    relay = bridge.Relay(B, "AIza"+"x"*35, "engine@example.invalid", password)
    relay.base = f"{DB}/fg3/{B.acquisition_id}/{R}/"
    real_session = bridge.session

    def local():
        http = real_session()
        original = http.request
        def request(method, url, **kwargs):
            if url.startswith(DB+"/"):
                kwargs.setdefault("params", {})["ns"] = PROJECT+"-default-rtdb"
            elif url != LOGIN:
                raise AssertionError("unexpected network target")
            return original(method, url, **kwargs)
        http.request = request
        return http

    monkeypatch.setattr(bridge, "session", local)
    with local() as http:
        device = bridge.Relay(B, "AIza"+"x"*35, "gateway@example.invalid", password)
        token = device.login(http)
        engine = relay.login(http)
        relay.check_access()
        assert relay.events.empty() and relay.outgoing.empty()
        device.base=relay.base
        with pytest.raises(bridge.Denied):
            device.check_access()
        unverified = bridge.Relay(B, "AIza"+"x"*35, "unverified@example.invalid", password).login(http)

        def call(method, path, identity, value=None):
            return http.request(method, relay.base+path+".json", params={"auth":identity},
                                json=value, timeout=2, allow_redirects=False)

        def upload(data):
            assert call("PUT", "up", token, "DATA3,"+data.hex()).status_code == 200

        sample = wire(1, 1, t=66)
        valid = "DATA3,"+sample.hex()
        for identity in (None, engine, unverified):
            assert call("PUT", "up", identity, valid).status_code in (401, 403)
        assert call("GET", "up", token).status_code in (401, 403)
        assert call("PUT", "up", token, "unverified").status_code in (401, 403)
        assert call("PUT", "ask", token, "ASK3,46473351"+"0"*128).status_code in (401, 403)
        assert call("PUT", "../B41-F1-R2/up", token, valid).status_code in (401, 403)
        # Exercise new boot messages only in the disposable sibling namespace.
        lab = replace(config(tmp_path/"lab.sqlite"),binding=replace(BIND,nodes=BIND.nodes[:1]))
        def trial_call(method, slot, identity, value=None):
            url = relay.base.replace("/fg3/", "/fg4/")+slot+".json"
            return http.request(method,url,params={"auth":identity},json=value,timeout=2,allow_redirects=False)

        with FG3EmulatorRuntime(lab,{R:KEYS[R]}) as offline:
            send(offline,wire(1,1),2)
            witness = Trial(offline,tmp_path/"lab-witness.sqlite")
            witness.provision_fixture()
            hello = offer(witness)
            assert call("PUT","up",token,hello).status_code in (401,403)
            legacy = bridge.Relay(B, "AIza"+"x"*35, "legacy@example.invalid", password).login(http)
            for identity in (None, unverified, engine, legacy):
                assert trial_call("PUT","up",identity,"12345678:"+hello).status_code in (401,403)
            assert trial_call("PUT","up",token,hello).status_code in (401,403)
            radio=bridge.WitnessRelay(B,"AIza"+"x"*35,"engine@example.invalid",password)
            radio.base=relay.base.replace("/fg3/","/fg4/")
            def exchange(value, at):
                assert trial_call("PUT","up",token,"12345678:"+value).status_code == 200
                answer = witness.receive(radio.parse(trial_call("GET","up",engine).json()),at)
                assert trial_call("PUT","ask",token,answer).status_code in (401,403)
                assert trial_call("PUT","ask",engine,answer).status_code == 200
                return trial_call("GET","ask",token).json()
            grant = exchange(hello,3)
            assert exchange(readback(witness,grant),4).startswith("ASK3,46473443")
            assert witness.head()[0] == 1
            first = wire(2,1)
            upload(first)
            challenge = witness.receive(call("GET","up",engine).json(),5)
            assert call("PUT","ask",engine,challenge).status_code == 200
            upload(reply((call("GET","ask",token).json()+"\n").encode(),first))
            witness.receive(call("GET","up",engine).json(),5.1)
            assert witness.head()[0] == 2
            # Real loopback SSE, including identical signed offers after lost A and C.
            with closing(bridge.relay_inputs(offline,6,radio,witness=witness)) as stream:
                def tick():
                    offline.process(next(stream))
                until_time=time.monotonic()+9
                tick()
                while offline.gateway_link!="Firebase relay connected":
                    assert time.monotonic()<until_time
                    tick()
                def transmit(value):
                    assert trial_call("PUT","up",token,secrets.token_hex(4)+":"+value).status_code==200
                    while True:
                        assert time.monotonic()<until_time
                        tick()
                        answer=trial_call("GET","ask",token).json()
                        if answer and answer[45:77]==value[-32:]:
                            return answer
                hello=offer(witness,floor=2,boot=4)
                grant=transmit(hello)
                assert transmit(hello)==grant
                report=readback(witness,grant,boot=4,floor=3)
                assert transmit(report)==transmit(report)
                packet=wire(3,1,g=-1)
                challenge=transmit("DATA3,"+packet.hex())
                proof=reply((challenge+"\n").encode(),packet)
                assert trial_call("PUT","up",token,"abcdef12:DATA3,"+proof.hex()).status_code==200
                while witness.head()[0]!=3:
                    assert time.monotonic()<until_time
                    tick()
        upload(wire(1, 9))
        with CommissionedRuntime(cfg, {R:KEYS[R]}) as rt:
            rt.store.transport = "rtdb"
            rt.gateway_link = "Waiting"
            with closing(bridge.relay_inputs(rt, 0, relay)) as stream:
                def exercise():
                    until_time = time.monotonic()+8
                    sent = answered = interrupted = False
                    packet = sample
                    for item in stream:
                        assert time.monotonic() < until_time
                        yield item
                        if rt.gateway_link == "Firebase relay connected" and not sent:
                            sent = True
                            upload(packet)
                        if item.silent_room and rt.gate.pending and not answered:
                            if not interrupted:
                                assert not rt.health()["outstanding"]
                            for _ in range(12):
                                value = call("GET","ask",token).json()
                                if value and packet[-16:].hex() in value:
                                    break
                                time.sleep(.02)
                            assert value
                            upload(reply((value+"\n").encode(), packet))
                            answered = True
                        if rt.counts["fg3_verified"] == 1 and not interrupted:
                            interrupted = True
                            relay.failed.set()
                            upload(wire(1, 2))
                        if item.event and item.event.kind == bridge.Kind.DISCONNECT:
                            packet = wire(1, 3)
                            sent = answered = False
                            assert rt.health()["active"] == 1
                        if rt.counts["fg3_verified"] == 2:
                            return
                consume(rt, exercise(), 1, None)
            assert rt.gate.heads[R].seq == 3 and rt.health()["active"] == 1
        with CommissionedRuntime(cfg, {R:KEYS[R]}) as rt:
            approved = replace(plan(tmp_path), binding=B)
            worker, reporter = approved.start(rt, attempts=10)
            reporter.poll()
            until(worker, lambda: reporter.sent and not rt.health()["outstanding"])
            receipts = [json.loads(v["body"]) for k,v in sdk.saved.items() if "/events/" in k]
            assert {v["kind"] for v in receipts} >= {"telemetry","incident"}
            assert all(v["payload"]["fg3"]["transport"] == "rtdb" and v["room"] == R for v in receipts)
            assert all(v["notice"].startswith("FG3 GATEWAY /") for v in receipts)


def test_old_connection_cannot_send_a_queued_challenge(monkeypatch):
    relay = bridge.Relay(B, "AIza"+"x"*35, "engine@example.invalid", "fixture")
    relay.connection = 2
    relay.outgoing.put(("previous", time.monotonic()+5, "old-token", 1))
    sent = []

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def put(self, *args, **kwargs):
            sent.append(True)
            raise AssertionError("stale request")

    monkeypatch.setattr(bridge, "session", Fake)
    original = relay.outgoing.get
    def take(**kwargs):
        relay.stop.set()
        return original(**kwargs)
    monkeypatch.setattr(relay.outgoing, "get", take)
    relay.writer()
    assert not sent


def test_relay_project_fence():
    for invalid in ("other.firebaseio.com", B.relay+".example.org", "http://localhost"):
        with pytest.raises(ValueError):
            replace(B, relay=invalid)


def test_offline_generator():
    settings = dict(project="fg-example", location="asia-south1", relay=B.relay, api_key="AIza"+"x"*35,
                    app_id="1:111:web:aaa", sender="sender", reporter="reporter", enabled=True,
                    gateway_email="gateway@example.invalid", engine_email="engine@example.invalid", ledger="quota.db")
    docs = documents(replace(B, destination=None, relay=None), settings)
    assert docs["commission.json"]["binding"] == B.public()
    assert docs["viewer.json"]["session"]["stream"] == docs["claims.json"]["viewer"]["fireguard_stream"]
    assert docs["claims.json"]["gateway"]["fg3_room"] == R
    assert "email" not in json.dumps(docs["viewer.json"])
    assert literal('a"b') == '"\\x61\\x22\\x62"'
    with pytest.raises(ValueError):
        documents(B, settings)
