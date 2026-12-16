"""Explicitly launched by tools/check_firebase.py. No default test opens a socket."""
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from uuid import uuid4

from firebase_admin import auth
import pytest

from detection_engine.contract import Source
from detection_engine.delivery import Ack, encode
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.stream import decode

SRC = Source("mock-serial:batch-h", True)
REPLAY = Source("session-replay:batch-h", False)


def config(path):
    return Config(database=path, telemetry_every=1, outbox_limit=75000)


def emit(rt, n=1, gas=4095, src=SRC):
    event, = decode(src, [f"DATA,B1-F1-R1,{n},25.0,55.0,{gas},1850\n".encode()])
    assert event.reading
    rt.process(Input(src, n * 2., event))


def rows(rt):
    return rt.store.db.execute("SELECT id,body,checksum FROM pending ORDER BY rowid").fetchall()


def poll_until(worker, done):
    end = time.monotonic() + 15
    while not done():
        assert time.monotonic() < end, worker.paused
        worker.poll()
        time.sleep(.01)


def test_first_commit_then_lose_ack():
    with Runtime(config(Path(os.environ["FG_TEST_DB"]))) as rt:
        for n in range(1, 9):
            emit(rt, n)
        pending = rows(rt)
        assert len(pending) >= 8
        key, body, checksum = pending[0]
        msg = json.loads(body)
        with closing(FirestoreEmulator(SRC)) as sdk:
            assert sdk.send(msg) == Ack(key, True)
            assert sdk.status == "created"
            ref = sdk.client.document(f"{sdk.scope}/events/{key}")
            assert ref.get(timeout=2, retry=None).to_dict() == dict(body=body, checksum=checksum)
            assert sdk.send(msg) == Ack(key, True) and sdk.status == "duplicate"
        # Simulate crash after the receiver committed, before the owner applied ACK.
        assert rows(rt) == pending
        Path(os.environ["FG_SNAPSHOT"]).write_text(encode(pending), encoding="utf8")


def test_first_c01_after_lost_ack(tmp_path):
    with Runtime(config(tmp_path / "collision.sqlite")) as rt:
        emit(rt, gas=320)
        key, body, checksum = rows(rt)[0]
        with closing(FirestoreEmulator(SRC)) as sdk:
            ref = sdk.client.document(f"{sdk.scope}/events/{key}")
            before = ref.get(timeout=2, retry=None).to_dict()
            assert before and before["body"] != body
            assert rt.store.deliver(sdk, budget=1) == 0
            assert sdk.status == "conflict" and rt.store.counts()["dead"] == 1
            assert rows(rt)[0] == (key, body, checksum)
            assert ref.get(timeout=2, retry=None).to_dict() == before


def test_first_client_rules_and_replay(tmp_path):
    require_emulators()
    with Runtime(config(tmp_path / "replay.sqlite")) as rt:
        emit(rt, src=REPLAY)
        replay = json.loads(rows(rt)[0][1])
    with Runtime(config(tmp_path / "client.sqlite")) as rt:
        emit(rt)
        key, body, _ = rows(rt)[0]
    with closing(FirestoreEmulator(SRC)) as sdk, closing(FirestoreEmulator(REPLAY)) as other:
        assert sdk.send(json.loads(body)).accepted
        assert not sdk.send(replay).accepted and sdk.status == "configuration"
        assert not other.send(json.loads(body)).accepted
        assert other.send(replay).accepted and not replay["synthetic"]
        email = f"{uuid4().hex}@example.invalid"
        password = secrets.token_urlsafe(24)
        operator = auth.create_user(email=email, password=password, app=sdk.app)
        grant = f"{sdk.scope}/operators/{operator.uid}"
        sdk.client.document(grant).create({"operator": True}, timeout=2, retry=None)
        args = dict(email=email, password=password, path=f"{sdk.scope}/events/{key}",
                    body=body, grantPath=grant,
                    replayPath=f"{other.scope}/events/{replay['idempotency_key']}")
        check = subprocess.run(["node", str(Path(__file__).with_name("firebase_rules.mjs"))],
                               input=json.dumps(args), text=True, timeout=35)
        assert check.returncode == 0


def test_first_wrong_ack_after_real_commit(tmp_path):
    class Wrong(FirestoreEmulator):
        def send(self, envelope):
            ack = super().send(envelope)
            assert ack.accepted
            return Ack("wrong-key", True)

    with Runtime(config(tmp_path / "wrong.sqlite")) as rt:
        emit(rt, 12)
        original = rows(rt)
        worker = rt.start_delivery(lambda: Wrong(SRC), budget=1)
        poll_until(worker, lambda: worker.paused)
        assert rt.store.stats["invalid_acks"] == 1 and rows(rt) == original


def test_offline_unreachable():
    with Runtime(config(Path(os.environ["FG_TEST_DB"]))) as rt:
        assert encode(rows(rt)) == Path(os.environ["FG_SNAPSHOT"]).read_text(encoding="utf8")
        worker = rt.start_delivery(lambda: FirestoreEmulator(SRC, timeout=.5), budget=10)
        poll_until(worker, lambda: worker.paused)
        assert worker.paused in ("unavailable", "deadline")
        assert rt.store.counts()["dead"] == 0
        assert encode(rows(rt)) == Path(os.environ["FG_SNAPSHOT"]).read_text(encoding="utf8")


def test_restart_reconcile_and_drain():
    with Runtime(config(Path(os.environ["FG_TEST_DB"]))) as rt:
        before = rows(rt)
        assert encode(before) == Path(os.environ["FG_SNAPSHOT"]).read_text(encoding="utf8")
        key, body, checksum = before[0]
        with closing(FirestoreEmulator(SRC)) as sdk:
            assert sdk.send(json.loads(body)) == Ack(key, True)
            assert sdk.status == "duplicate"  # imported receipt survived process restart
            worker = rt.start_delivery(lambda: FirestoreEmulator(SRC), budget=100, rate=20)
            poll_until(worker, lambda: not rt.store.counts()["pending"] or worker.paused)
            assert not worker.paused and rt.store.counts() == {"pending": 0, "dead": 0}
            assert rt.store.stats["acknowledged"] == len(before)
            for key, body, checksum in before:
                ref = sdk.client.document(f"{sdk.scope}/events/{key}")
                assert ref.get(timeout=2, retry=None).to_dict() == dict(body=body, checksum=checksum)
        print(f"Verified {len(before)} exact receipts after replaying sender backlog")


@pytest.mark.parametrize("variable,bad", [
    ("GCLOUD_PROJECT", "wrong"), ("GOOGLE_CLOUD_PROJECT", "demo-other"),
    ("FIRESTORE_EMULATOR_HOST", ""), ("FIRESTORE_EMULATOR_HOST", "other:8080"),
    ("FIREBASE_AUTH_EMULATOR_HOST", "localhost:1234"),
    ("GOOGLE_APPLICATION_CREDENTIALS", "forbidden")])
def test_first_guards(monkeypatch, variable, bad):
    monkeypatch.setenv(variable, bad)
    with pytest.raises(ValueError):
        FirestoreEmulator(SRC)


def test_first_physical_rejected():
    with pytest.raises(ValueError):
        FirestoreEmulator(Source("gateway:demo", False))
