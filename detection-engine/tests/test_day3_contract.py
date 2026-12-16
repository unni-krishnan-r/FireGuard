"""Offline review vectors only. No receiver, transport or complete schema validator."""
from copy import deepcopy
import json
from pathlib import Path
import re
from unittest.mock import Mock

import pytest

from detection_engine.advisory import Advice
from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend, envelopes, source_notice, REPLAY_NOTICE
from detection_engine.fusion import Health, Severity
from detection_engine.monitor import RoomState
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode

HERE = Path(__file__).parent
CASES = json.loads((HERE / "fixtures/day3_contract.json").read_bytes())
SCHEMA = json.loads((HERE.parent / "docs/proposal-v1.schema.json").read_bytes())
SOURCE = Source("mock-serial:day3", True)
ROOM = "B1-F1-R101"


def feed(rt, gas=4095):
    wire = f"DATA,{ROOM},1,25.0,55.0,{gas},1850\n"
    event, = decode(SOURCE, [wire.encode()])
    rt.process(Input(SOURCE, 2.0, event))


def config(path):
    return Config(database=path, telemetry_every=1, settings=Settings(polarity=Polarity.FALLING))


def emit(path, gas=4095):
    mock = MockBackend()
    with Runtime(config(path)) as rt:
        feed(rt, gas)
        rt.store.deliver(mock)
    return {m["kind"]: m for m in mock.received.values()}


@pytest.fixture(scope="module")
def messages(tmp_path_factory):
    return emit(tmp_path_factory.mktemp("proposal") / "test.sqlite")


def review(m):
    """Selected v1 constraints plus proposed semantic checks, on known fixture shapes."""
    if m["schema"] != "fireguard.proposal.v1":
        return "version"
    if len(m["room"]) > 15 or not re.fullmatch(r"B[0-9]+-F[0-9]+-R[0-9]+", m["room"]):
        return "room"
    p = m["payload"]
    if m["kind"] == "telemetry":
        if type(p["sequence"]) is not int or not 0 <= p["sequence"] < 2**32:
            return "sequence"
        for name, reading in p["fields"].items():
            value = reading["value"]
            if (reading["quality"] == "valid") != (value is not None):
                return "quality"
            if name.endswith("_adc") and value is not None:
                if type(value) is not int or not 0 <= value <= 4095:
                    return "ADC"
    else:
        for outer, inner, label in (("room", "room", "room"), ("at_s", "at_s", "time"),
                                    ("config", "config_version", "config")):
            if m[outer] != p[inner]:
                return label + " mismatch"
        if m["kind"] == "incident":
            if not re.fullmatch("[a-f0-9]{24}", p["incident_id"] or ""):
                return "incident ID"
            if p["action"] not in ("open", "escalate", "close"):
                return "incident action"


@pytest.mark.parametrize("kind,path,value,reason", CASES)
def test_proposed_rejection(messages, kind, path, value, reason):
    msg = deepcopy(messages[kind])
    assert review(msg) is None
    *parents, field = path.split(".")
    target = msg
    for name in parents:
        target = target[name]
    target[field] = value
    assert review(msg) == reason


def test_observed_fanout(messages):
    assert set(messages) == {"incident", "severity", "health", "telemetry"}
    assert len({m["idempotency_key"] for m in messages.values()}) == 4
    assert len({m["payload"]["transition_id"] for k, m in messages.items()
                if k != "telemetry"}) == 1
    for m in messages.values():
        assert set(m) == set(SCHEMA["required"])
        assert m["notice"] in SCHEMA["properties"]["notice"]["enum"]
        assert review(m) is None


def test_observed_same_coordinate_changed_content(messages, tmp_path):
    first = messages["telemetry"]
    changed = emit(tmp_path / "other.sqlite", 320)["telemetry"]
    key = first["idempotency_key"]
    assert changed["idempotency_key"] == key and changed["payload"] != first["payload"]
    mock = MockBackend()
    assert mock.send(first).accepted
    assert mock.send(changed) == Ack(key, False, retryable=False)
    assert mock.received == {key: first}


def test_mock_preserves_snapshot_and_accepts_reordered_retry(messages):
    original = messages["telemetry"]
    key = original["idempotency_key"]
    sent = deepcopy(original)
    mock = MockBackend()
    assert mock.send(sent).accepted
    saved = mock.received[key]
    sent["payload"]["fields"]["mq2_adc"]["value"] = 320
    assert mock.send(sent) == Ack(key, False, retryable=False)
    retry = dict(reversed(list(original.items())))
    assert mock.send(retry).accepted
    assert mock.received == {key: original} and mock.received[key] is saved
    # A new mock has no durable receipt for this key.
    assert MockBackend().send(sent).accepted


def test_mock_transport_failure_retries_before_acceptance(messages):
    original = messages["telemetry"]
    mock = MockBackend(failures=1)
    assert mock.send(original) == Ack(original["idempotency_key"], False, retryable=True)
    assert not mock.received
    assert mock.send(original).accepted


@pytest.mark.parametrize("fault", ["lost", "wrong_key"])
def test_mock_conflict_during_sender_recovery(tmp_path, fault):
    first = config(tmp_path / "first.sqlite")
    other = config(tmp_path / "other.sqlite")
    receiver = MockBackend()
    row = "SELECT id,body,checksum FROM pending ORDER BY rowid LIMIT 1"

    def interrupt_reply(msg):
        assert receiver.send(msg).accepted
        if fault == "lost":
            raise TimeoutError
        return Ack("wrong", True)

    adapter = Mock()
    adapter.send.side_effect = interrupt_reply
    with Runtime(first) as rt:
        feed(rt)
        saved = rt.store.db.execute(row).fetchone()
        assert rt.store.deliver(adapter, now=0, budget=1) == 0
        assert rt.store.stats["adapter_errors" if fault == "lost" else "invalid_acks"] == 1
    key, body, _ = saved
    assert receiver.received == {key: json.loads(body)}

    with Runtime(other) as rt:
        feed(rt, gas=320)
        conflict = rt.store.db.execute(row).fetchone()
        assert conflict[0] == key and conflict[1] != body
        assert rt.store.deliver(receiver, now=0, budget=1) == 0
        assert rt.store.counts()["dead"] == 1
    with Runtime(other) as rt:
        dead = rt.store.db.execute("SELECT id,body,checksum FROM pending WHERE dead=1")
        assert dead.fetchall() == [conflict]

    with Runtime(first) as rt:
        assert rt.store.db.execute(row).fetchone() == saved
        assert rt.store.deliver(receiver, now=0.5, budget=1) == 0
        assert rt.store.deliver(receiver, now=1, budget=1) == 1
        assert not rt.store.db.execute("SELECT 1 FROM pending WHERE id=?", (key,)).fetchone()
    assert receiver.received == {key: json.loads(body)}


def test_observed_ack_loss_restart(tmp_path):
    cfg = config(tmp_path / "restart.sqlite")
    adapter = Mock()
    adapter.send.side_effect = TimeoutError()
    with Runtime(cfg) as rt:
        feed(rt)
        assert rt.store.deliver(adapter, now=0) == 0
    original, = adapter.send.call_args.args
    receiver = MockBackend()
    with Runtime(cfg) as rt:
        assert rt.store.deliver(receiver, now=0.5) == 0
        assert rt.store.deliver(receiver, now=1) == 4
    assert receiver.received[original["idempotency_key"]] == original


def test_observed_lifecycle_at_publish_boundary():
    state = RoomState(SOURCE, ROOM, Settings(), 0)
    ids = []
    for i, (severity, action) in enumerate([(Severity.WATCH, "open"),
                                            (Severity.WARNING, "escalate"),
                                            (Severity.NORMAL, "close")], 1):
        snap = state.publish(float(i), i, severity, Health.HEALTHY, [], {}, None)
        batch = envelopes(state, snap, None, Advice(None, False, False, False), None, False)
        incident, = [m for m in batch if m["kind"] == "incident"]
        assert review(incident) is None and incident["payload"]["action"] == action
        ids.append(incident["payload"]["incident_id"])
    assert len(set(ids)) == 1 and state.incident is None


def test_observed_replay_of_nonsynthetic_input():
    # Metadata only. No physical recording or port.
    notice = source_notice(Source("session-replay:example", False))
    assert notice == REPLAY_NOTICE and notice in SCHEMA["properties"]["notice"]["enum"]
