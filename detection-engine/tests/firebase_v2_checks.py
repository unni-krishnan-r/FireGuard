"""Explicit extra phase of tools/check_firebase.py, on disposable local services."""
from contextlib import closing
from dataclasses import replace
import json

from firebase_checks import config, emit, poll_until, rows
from detection_engine.contract import Source
from detection_engine.delivery import Ack
from detection_engine.firestore_emulator import FirestoreEmulator
from detection_engine.runtime import Runtime
from detection_engine.settings import Polarity, Settings


def test_deferred_receipts_with_budget_and_restart(tmp_path):
    src = Source("mock-serial:v2-budget", True)
    cfg = replace(config(tmp_path / "v2.sqlite"), continuity=True, outbox_limit=4)
    with Runtime(cfg) as rt:
        for seq in range(1, 6):
            emit(rt, seq, 320 if seq <= 4 else 4095, src)
        original = rows(rt)
        assert rt.health()["pending"] == 4 and rt.health()["deferred"] == 4
        with closing(FirestoreEmulator(src)) as sdk:
            # Simulated lost ACK for the first telemetry message.
            assert sdk.send(json.loads(original[0][1])) == Ack(original[0][0], True)
        worker = rt.start_delivery(lambda: FirestoreEmulator(src), budget=2, rate=20)
        poll_until(worker, lambda: worker.paused)
        assert worker.paused == "budget_exhausted" and len(rows(rt)) == 6
        assert rt.health()["active"] == 1
    with Runtime(cfg) as rt:
        worker = rt.start_delivery(lambda: FirestoreEmulator(src), budget=10, rate=20)
        poll_until(worker, lambda: not rt.health()["outstanding"] or worker.paused)
        assert not worker.paused and rt.health()["active"] == 1
        with closing(FirestoreEmulator(src)) as sdk:
            for key, body, checksum in original:
                doc = sdk.client.document(f"{sdk.scope}/events/{key}")
                assert doc.get(timeout=2, retry=None).to_dict() == dict(body=body, checksum=checksum)


def test_conflicting_deferred_open_fences_dependents(tmp_path):
    src = Source("mock-serial:v2-conflict", True)
    cfg = replace(config(tmp_path / "v2.sqlite"), continuity=True, outbox_limit=4,
                  settings=Settings(polarity=Polarity.FALLING))
    with Runtime(cfg) as rt:
        for seq in range(1, 10):
            emit(rt, seq, 4095 if seq == 5 else 320, src)
        original = [json.loads(body) for _, body, _ in rows(rt)]
        opening = next(m for m in original if m["kind"] == "incident")
        assert any(m["kind"] == "incident" and m["payload"]["action"] == "close" for m in original)
        with closing(FirestoreEmulator(src)) as sdk:
            opening["payload"]["advisory"]["score"] = .125
            assert sdk.send(opening).accepted
            rt.store.deliver(sdk, budget=20)
            assert rt.health()["reconciliation_required"] and rt.health()["dead"] == 1
            remaining = [json.loads(body) for _, body, _ in rows(rt)]
            assert any(m["kind"] == "incident" and m["payload"]["action"] == "close"
                       for m in remaining)
            assert all(m["kind"] != "telemetry" for m in remaining)
            assert sdk.send(opening).accepted and sdk.status == "duplicate"
