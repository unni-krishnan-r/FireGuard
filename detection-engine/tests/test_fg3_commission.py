"""Fabricated frames, disposable stores and mocked SDK only. No hardware or cloud."""
from dataclasses import replace
from http.client import HTTPConnection
import json

import pytest

from detection_engine.fg3_receipts import LocalViewerRuntime, CommissionedRuntime
from detection_engine.local_view import dashboard, Projection
from test_background import until
from test_commission import BINDING, plan, safe, sdk
from test_restart import BIND, KEYS, R, ROOMS, config, item, reply, wire


def setup_cfg(path, pinned=False):
    return replace(config(path), binding=replace(BIND, environment="operational",
                   destination=BINDING.destination if pinned else None))


def exchange(rt, raw, at):
    def packet(frame, t):
        return replace(item(frame, t), source=rt.cfg.binding.source)
    rt.process(packet(raw, at))
    ask, = rt.requests()
    return rt.process(packet(reply(ask, raw), at+.02))


def test_commissioned_recovery_and_room_scope(tmp_path, monkeypatch, sdk):
    cfg = setup_cfg(tmp_path/"registered", True)
    approved = replace(plan(tmp_path), binding=cfg.binding)
    monkeypatch.setenv("FIREGUARD_COMMISSION", cfg.binding.destination+"/"+cfg.binding.demo_id)
    with pytest.raises(ValueError):
        LocalViewerRuntime(cfg, KEYS)
    with pytest.raises(ValueError):
        CommissionedRuntime(setup_cfg(tmp_path/"unpinned"), KEYS)
    with CommissionedRuntime(cfg, KEYS) as rt:
        with pytest.raises(ValueError):
            replace(approved, enabled=False).start(rt)
        with pytest.raises(ValueError):
            rt.start_delivery(approved.event_writer)
        with pytest.raises(ValueError):
            Projection(rt)
        exchange(rt, wire(1, 1, t=66), 2)
        exchange(rt, wire(1, 1, room=ROOMS[1], g=-1), 3)
        assert not sdk.saved
    with CommissionedRuntime(cfg, KEYS) as rt:
        sdk.lose = True
        worker, publisher = approved.start(rt, attempts=20, rate=3)
        publisher.poll()
        until(worker, lambda: worker.paused == "deadline")
        until(worker, lambda: publisher.sent and not rt.health()["outstanding"])
        receipts = [v for k,v in sdk.saved.items() if "/events/" in k]
        assert {v["sample_room"] for v in receipts if "sample_room" in v} == set(ROOMS[:2])
        assert [v["state_room"] for v in receipts if v.get("incident")] == [R]
        assert all(json.loads(v["body"])["payload"]["fg3"]["verified_ms"] for v in receipts)
        assert all(v["acquisition_id"] == cfg.binding.acquisition_id for v in receipts)
        status, = [v for k,v in sdk.saved.items() if k.endswith("/runtime/current")]
        assert set(status["fg3"]) == set(ROOMS)
        assert all(k.startswith("environments/operational/") for k in sdk.saved)
    with pytest.raises(ValueError):
        LocalViewerRuntime(setup_cfg(cfg.database), KEYS)


def test_local_projection_only_after_proof(tmp_path, safe):
    cfg = setup_cfg(tmp_path/"capture")
    with LocalViewerRuntime(cfg, KEYS) as rt:
        assert not json.loads(Projection(rt).data)["receipts"]
        exchange(rt, wire(1, 1, t=66), 2)
        assert not rt.publisher and not rt.delivery
    with LocalViewerRuntime(cfg, KEYS) as rt:
        (tmp_path/"index.html").write_text("viewer")
        secret = "disposable-test-fixture"
        with dashboard(rt, tmp_path, secret, port=0) as (port, _):
            def request(headers, path="/api/fg3"):
                client = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    client.request("GET", path, headers=headers)
                    r = client.getresponse()
                    assert not r.getheader("Access-Control-Allow-Origin")
                    return r.status, r.read()
                finally:
                    client.close()
            headers = {"Authorization": "Bearer "+secret}
            assert request({})[0] == 401
            assert request({**headers, "Host":"example.invalid"})[0] == 403
            assert request({**headers, "Sec-Fetch-Site":"cross-site"})[0] == 403
            assert request(headers, "/capture")[0] == 404
            assert request({}, "/?mode=local") == (200, b"viewer")
            status, payload = request(headers)
            assert status == 200 and b"fg3_seal" not in payload
            data = json.loads(payload)
            assert data["session"]["binding"] == cfg.binding.public()
            events = [json.loads(v["body"]) for v in data["receipts"].values()]
            assert {e["stream"] for e in events} == {data["session"]["stream"]}
            assert any(e["kind"] == "incident" and e["payload"]["severity"] == "CRITICAL" for e in events)
            assert all(e["room"] == R for e in events)
        rt.store.db.execute("UPDATE pending SET fg3_seal='bad'")
        with pytest.raises(ValueError, match="damaged"):
            Projection(rt)
        rt.store.db.rollback()
