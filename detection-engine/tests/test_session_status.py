from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

from detection_engine.binding import Binding
from detection_engine.contract import Source
from detection_engine.delivery import MockBackend
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.runtime_status import StatusPublisher, snapshot
from detection_engine.stream import decode

FIXTURE = json.loads((Path(__file__).resolve().parents[2]/"src/demo-sessions.json").read_text())
BOUND = Binding.parse(json.dumps(FIXTURE[0]["binding"]))


def config(tmp_path):
    return Config(database=tmp_path/"bound.sqlite", continuity=True, binding=BOUND,
                  outbox_limit=4, telemetry_every=1)


def push(rt, n, room="B1-F1-R1", source=BOUND.source):
    event, = decode(source, [f"DATA,{room},{n},25.0,55.0,320,1850\n".encode()])
    return rt.process(Input(source, 2.*n, event))


@pytest.mark.parametrize("item", FIXTURE)
def test_one_to_three_physical_registrations(item):
    b = Binding.parse(json.dumps(dict(item["binding"], environment="operational")))
    assert b.source == Source("gateway:"+b.gateway, False)
    assert b.public()["nodes"] == item["binding"]["nodes"]


@pytest.mark.parametrize("bad", [
    {"environment":"live"}, {"gateway":"bad/path"}, {"demo_id":BOUND.acquisition_id},
    {"acquisition_id":"a"}, {"nodes":{}}, {"nodes":{"B1-F1-R1":"X","B1-F1-R2":"X"}},
    {"nodes":{"B1-F1-R1/":"A"}}, {"nodes":{f"B1-F1-R{i}":f"N{i}" for i in range(4)}},
])
def test_invalid_binding(bad):
    with pytest.raises(ValueError):
        Binding.parse(json.dumps({**BOUND.public(), **bad}))


def test_no_implicit_attach_or_reparent(tmp_path):
    cfg = config(tmp_path)
    legacy = replace(cfg, binding=None)
    with Runtime(legacy) as rt:
        push(rt, 1)
        original = rt.store.db.execute("SELECT id,body,checksum FROM pending").fetchall()
    with pytest.raises(ValueError):
        Runtime(cfg)
    with Runtime(legacy) as rt:
        assert rt.store.db.execute("SELECT id,body,checksum FROM pending").fetchall() == original
    bound = replace(cfg, database=tmp_path/"fresh.sqlite")
    with Runtime(bound) as rt:
        push(rt, 1)
        assert rt.store.db.execute("SELECT id,body,checksum FROM pending").fetchall() == original
    for binding in (None, replace(BOUND, site="Elsewhere"), replace(BOUND,nodes=BOUND.nodes[:1])):
        with pytest.raises(ValueError):
            Runtime(replace(bound, binding=binding))
    with Runtime(bound) as rt:
        assert rt.health()["pending"] == len(original)


def test_wrong_source_and_unregistered_room_do_not_change_detection(tmp_path):
    with Runtime(config(tmp_path)) as rt:
        assert push(rt, 1, source=Source("gateway:batch-k",False)) is None
        assert push(rt, 1, room="B2-F1-R1") is None
        assert rt.health()["outstanding"] == 0
        assert push(rt, 1) and rt.counts["registration_rejected"] == 2


def test_operational_has_no_cloud_status(tmp_path):
    b = replace(BOUND,environment="operational")
    with Runtime(replace(config(tmp_path),binding=b)) as rt:
        assert push(rt,1,source=b.source)
        assert snapshot(rt,100)["binding"]["environment"] == "operational"
        with pytest.raises(ValueError):
            rt.start_status()


def test_bounded_failed_publication_independent_of_detection(tmp_path,monkeypatch):
    entered, release = Event(), Event()
    class Slow:
        def publish(self,data):
            entered.set()
            release.wait(5)
            raise TimeoutError
        def close(self):
            pass
    clock = [0]
    monkeypatch.setattr("detection_engine.runtime_status.monotonic",lambda:clock[0])
    with Runtime(config(tmp_path)) as rt, closing(StatusPublisher(rt,factory=lambda b:Slow())) as p:
        assert snapshot(rt,1)["detection"] == "unknown"
        assert p.poll() and entered.wait(2)
        for n in range(1,21):
            push(rt,n)
            assert not p.poll()
        data = snapshot(rt,2)
        assert data["detection"] == "healthy" and data["sync"] == "unavailable"
        assert data["pending"] == 4 and data["deferred"] >= 16 and data["dead"] == 0
        assert data["expires_ms"]-data["updated_ms"] == 35000
        clock[0]=15
        assert p.poll()
        clock[0]=30
        assert not p.poll()
        release.set()
        end = monotonic()+2
        while not p.failures:
            assert monotonic()<end
            sleep(.01)
        assert push(rt,21) and not rt.failed


def test_wrong_adapter_keeps_pending(tmp_path):
    with Runtime(config(tmp_path)) as rt:
        push(rt,1)
        worker = rt.start_delivery(MockBackend,budget=2)
        end = monotonic()+2
        while not worker.paused:
            worker.poll()
            assert monotonic()<end
            sleep(.01)
        assert worker.paused == "adapter_error" and rt.health()["pending"]
