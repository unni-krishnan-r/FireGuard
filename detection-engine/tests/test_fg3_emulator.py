"""No sockets. Exercise the real FG3 gate, checkpoint, dispatcher and status projection."""
from dataclasses import replace
import json
import sqlite3

import pytest

from detection_engine.delivery import Ack, MockBackend, encode, fingerprint
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from detection_engine import firestore_emulator as transport
from detection_engine.runtime_status import snapshot
from test_background import until
from test_restart import BIND, KEYS, R, ROOMS, RestartRuntime, config, item, reply, send, tick, wire


def pending(rt):
    return [json.loads(row[0]) for row in rt.store.db.execute("SELECT body FROM pending ORDER BY position")]


@pytest.fixture
def sink(monkeypatch):
    class Offline(MockBackend):
        online = False
        reports = []

        def publish(self, report):
            self.reports.append(report)

        def send(self, envelope):
            self.status = "created" if self.online else "unavailable"
            return super().send(envelope) if self.online else Ack(envelope["idempotency_key"], False)

        def close(self):
            pass

    backend = Offline()
    def factory(source, *, binding):
        assert binding == BIND and source == BIND.source
        return backend
    monkeypatch.setattr(transport, "FirestoreEmulator", factory)
    monkeypatch.setenv("GCLOUD_PROJECT", transport.PROJECT)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", transport.PROJECT)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", transport.HOST)
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", transport.AUTH)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    return backend


def test_opt_in_boundary(tmp_path, sink, monkeypatch):
    cfg = config(tmp_path/"new")
    for bad in (replace(cfg, binding=replace(BIND, environment="operational")),
                replace(cfg, telemetry_every=0)):
        with pytest.raises(ValueError):
            FG3EmulatorRuntime(bad, KEYS)
    assert not cfg.database.exists()
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "localhost:8888")
        with pytest.raises(ValueError):
            rt.start_emulator(attempts=1)
        with pytest.raises(ValueError):
            rt.start_delivery(MockBackend)
        with pytest.raises(ValueError):
            rt.start_status()
        assert rt.delivery is rt.publisher is None
    with pytest.raises(ValueError):
        RestartRuntime(cfg, KEYS)
    local = config(tmp_path/"local")
    with RestartRuntime(local, KEYS) as rt:
        send(rt, wire(1, 1), 2)
    with pytest.raises(ValueError):
        FG3EmulatorRuntime(local, KEYS)


def test_status_and_attempt_limit(tmp_path, sink):
    with FG3EmulatorRuntime(config(tmp_path/"bounded"), KEYS) as rt:
        worker, publisher = rt.start_emulator(attempts=1)
        sample = wire(1, 1)
        rt.process(item(sample, 2))
        assert not publisher.sent and not worker.pending
        rt.process(item(reply(rt.requests()[0], sample), 2.1))
        until(worker, lambda: publisher.sent and worker.paused)
        assert sink.reports[-1]["fg3"][R] == {"coverage": "verified", "review": False}
        assert worker.remaining == 0 and worker.retry_at is None
        sink.online = True
        worker.poll()
        assert not sink.received and rt.health()["outstanding"]


def test_only_proven_once_and_healthy_siblings(tmp_path):
    cfg = config(tmp_path/"samples")
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        data = wire(1, 1, t=66)
        bad = data[:-1]+bytes([data[-1]^1])
        rt.process(item(bad, 1))
        assert not rt.requests() and not pending(rt)
        rt.process(item(data, 2))
        proof = reply(rt.requests()[0], data)
        rt.process(item(proof[:-1]+bytes([proof[-1]^1]), 2.1))
        assert not pending(rt) and not rt.health()["active"]
        assert snapshot(rt, 3)["fg3"][R]["review"]
        rt.process(item(proof, 2.2))
        saved = pending(rt)
        rt.process(item(proof, 2.3))
        rt.process(item(data, 2.4))
        assert not rt.requests() and pending(rt) == saved
        send(rt, wire(1, 1, ROOMS[1], g=-1), 3)
        samples = [m for m in pending(rt) if m["kind"] == "telemetry"]
        assert [m["room"] for m in samples] == list(ROOMS[:2])
        assert samples[0]["payload"]["fg3"]["incident"] and samples[0]["payload"]["fg3"]["severity"] == "CRITICAL"
        assert samples[1]["payload"]["fg3"]["faults"] == ["GAS_UNAVAILABLE"]
        assert samples[1]["payload"]["fg3"]["health"] == "DEGRADED"
        assert all(m["synthetic"] and m["payload"]["fg3"]["verified_ms"] for m in pending(rt))
        assert all(value not in encode(pending(rt)) for value in (data.hex(), proof.hex(), KEYS[R].hex()))
        tick(rt, 10)
        tick(rt, 18)
        assert pending(rt)[-1]["payload"]["fg3"]["verified_ms"] is None
        assert pending(rt)[-1]["payload"]["health"] == "OFFLINE"
        assert rt.health()["active"] == 1


def test_atomic_rollback_and_reopen(tmp_path, sink):
    cfg = config(tmp_path/"rollback")
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        rt.start_emulator(attempts=10)
        rt.store.db.execute("""CREATE TEMP TRIGGER abort_commit BEFORE UPDATE OF fg3_seal ON pending
                               BEGIN SELECT RAISE(ABORT,'rollback'); END""")
        with pytest.raises(sqlite3.IntegrityError):
            send(rt, wire(1, 1, t=66), 2)
        assert not pending(rt)
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        assert not pending(rt) and not rt.gate.heads and not sink.received
        assert rt.store.unresolved(R) == 1


def test_rewritten_checksum_cannot_forge_receipt(tmp_path, sink):
    cfg = config(tmp_path/"tamper")
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        send(rt, wire(1, 1), 2)
        event = pending(rt)[0]
        event["payload"]["fg3"]["verified_ms"] += 1
        body = encode(event)
        with rt.store.db:
            rt.store.db.execute("UPDATE pending SET body=?,checksum=?", (body, fingerprint(body)))
        worker, _ = rt.start_emulator(attempts=5)
        worker.poll()
        assert worker.paused == "sync_storage_error" and not sink.received
    with pytest.raises(ValueError, match="damaged FG3 emulator receipt"):
        FG3EmulatorRuntime(cfg, KEYS)


@pytest.mark.parametrize("restart", [True, False])
def test_network_outage_recovery_and_incident_order(tmp_path, sink, restart):
    cfg = replace(config(tmp_path/"buffer"), outbox_limit=4)
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        for n in range(1, 4):
            opened = send(rt, wire(1, n, g=805), 2*n)
        assert opened.severity == "WATCH"
        worker, _ = rt.start_emulator(attempts=100, rate=100)
        until(worker, lambda: worker.paused == "unavailable")
        escalated = send(rt, wire(1, 4, t=66), 8)
        assert escalated.severity == "CRITICAL" and escalated.incident_id == opened.incident_id
        assert rt.health()["deferred"] and not sink.received
        original = pending(rt)
        if not restart:
            sink.online = True
            until(worker, lambda: not rt.health()["outstanding"])
            assert len(sink.received) == len(original)
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        assert pending(rt) == (original if restart else [])
        assert rt.health()["active"] == 1
        rt.process(item(wire(1, 4, t=66), 9))
        assert not rt.requests()
        for n in range(5, 11):
            send(rt, wire(1, n, g=310+n), 2*n)
        sink.online = True
        worker, _ = rt.start_emulator(attempts=100, rate=100)
        until(worker, lambda: not rt.health()["outstanding"])
        incidents = [m["payload"] for m in sink.received.values() if m["kind"] == "incident"]
        assert [p["action"] for p in incidents] == ["open", "escalate", "close"]
        assert {p["incident_id"] for p in incidents} == {opened.incident_id}
        assert all(sink.received[m["idempotency_key"]] == m for m in original)
        assert not rt.health()["active"]
