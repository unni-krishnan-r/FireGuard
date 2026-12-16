"""Batch E: small deterministic boundary tests on disposable synthetic stores."""
from dataclasses import replace
import json
from unittest.mock import Mock

import pytest

from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend
from detection_engine.fusion import Health, Severity
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode


SRC = Source("batch-e-boundary", True)
ROOM = "B1-F1-R1"


def sample(seq, gas=320):
    raw = f"DATA,{ROOM},{seq},25.0,55.0,{gas},1850\n".encode()
    frame, = decode(SRC, [raw])
    return Input(SRC, float(seq*2), frame)


def config(tmp_path, limit):
    return Config(database=tmp_path / "test.sqlite", telemetry_every=1, outbox_limit=limit,
                  settings=Settings(polarity=Polarity.FALLING))


def rows(rt):
    return rt.store.db.execute("SELECT id,body,checksum,dead FROM pending ORDER BY rowid").fetchall()


@pytest.mark.parametrize("free", [0, 1, 2, 3])
def test_telemetry_can_block_entire_critical_transition(tmp_path, free):
    cfg = config(tmp_path, 4 + free)
    critical = sample(5, 4095)
    with Runtime(cfg) as rt:
        for seq in range(1, 5):
            rt.process(sample(seq))
        before = rows(rt)
        assert len(before) == 4
        assert all(json.loads(row[1])["kind"] == "telemetry" for row in before)
        with pytest.raises(OverflowError, match="outbox full"):
            rt.process(critical)
        assert rt.health()["reason"] == "outbox_capacity"
        assert rt.monitor.rooms[SRC, ROOM].severity == Severity.CRITICAL
        assert rows(rt) == before
        with pytest.raises(RuntimeError, match="failed"):
            rt.process(sample(6))

    with Runtime(cfg) as rt:
        assert rows(rt) == before and rt.health()["active"] == 0
        assert rt.monitor.tracker.histories[SRC, ROOM].head == 4
        assert rt.store.deliver(MockBackend()) == 4
        snap, _ = rt.process(critical)  # Explicit replay of the retained input.
        assert snap.severity == Severity.CRITICAL
        assert {json.loads(row[1])["kind"] for row in rows(rt)} == {
            "telemetry", "health", "incident", "severity"}
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[SRC, ROOM].incident == snap.incident_id
        assert rt.store.counts() == {"pending": 4, "dead": 0}


def test_dead_row_consumes_capacity_until_review(tmp_path):
    cfg = config(tmp_path, 4)
    negative = Mock()
    negative.send.side_effect = lambda m: Ack(m["idempotency_key"], False, False)
    with Runtime(cfg) as rt:
        rt.process(sample(1))
        assert rt.store.deliver(negative) == 0
        assert rt.store.counts() == {"pending": 0, "dead": 1}
        dead = rows(rt)[0]
        with pytest.raises(OverflowError):
            rt.process(sample(2, 4095))
    with Runtime(replace(cfg, outbox_limit=5)) as rt:
        assert rows(rt) == [dead]
        rt.process(sample(2, 4095))
        assert rt.store.counts() == {"pending": 4, "dead": 1}
        assert rt.store.deliver(MockBackend()) == 4
        assert rows(rt) == [dead]


def test_silent_health_events_while_incident_active(tmp_path):
    cfg = config(tmp_path, 6)
    with Runtime(cfg) as rt:
        snap, _ = rt.process(sample(1, 4095))
        for age, health in [(cfg.settings.stale_s, Health.STALE),
                            (cfg.settings.offline_s, Health.OFFLINE)]:
            held, _ = rt.process(Input(SRC, 2 + age, silent_room=ROOM))
            assert held.health == health and held.incident_id == snap.incident_id
        assert rt.store.counts() == {"pending": 6, "dead": 0}
        assert [json.loads(r[1])["kind"] for r in rows(rt)[-2:]] == ["health", "health"]
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[SRC, ROOM].incident == snap.incident_id
        assert rt.monitor.rooms[SRC, ROOM].health == Health.OFFLINE
