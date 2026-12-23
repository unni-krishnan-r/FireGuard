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
    for role in ("engine", "gateway", "unverified"):
        user = auth.create_user(email=role+"@example.invalid", email_verified=role!="unverified",
                                password=password, app=application)
        auth.set_custom_user_claims(user.uid, dict(fg3_role="gateway" if role=="unverified" else role,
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
