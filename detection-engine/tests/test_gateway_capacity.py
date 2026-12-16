"""Synthetic Gateway admission and monitoring. Never open a device."""
import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from detection_engine import gateway
from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend, fingerprint
from detection_engine.runtime import Input, Runtime
from detection_engine.stream import decode


def args(tmp_path, *extra):
    return gateway.arguments(["record-demo", "--db", str(tmp_path/"db"),
                              "--record", str(tmp_path/"session"), *extra])


@pytest.mark.parametrize("options,expected", [
    ([], (10000, 0)), (["--demo-preset"], (75000, 1)),
    (["--outbox-limit", "25000", "--telemetry-every", "5"], (25000, 5)),
])
def test_gateway_selection(tmp_path, options, expected):
    cfg = gateway.configuration(args(tmp_path, *options), "falling")
    assert (cfg.outbox_limit, cfg.telemetry_every) == expected


@pytest.mark.parametrize("options", [
    ["--outbox-limit", "3"], ["--outbox-limit", "1000001"], ["--outbox-limit", "1.5"],
    ["--demo-preset", "--outbox-limit", "40000"], ["--demo-preset", "--telemetry-every", "0"],
    ["--telemetry-every", "-1"],
])
def test_reject_invalid(tmp_path, options):
    with pytest.raises(SystemExit):
        args(tmp_path, *options)


def test_disk_preflight_before_capture(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024))
    device = Mock()
    with pytest.raises(SystemExit, match="headroom"):
        gateway.capture(args(tmp_path, "--demo-preset"), mock=device)
    assert not device.called and not (tmp_path/"session").exists()


def test_demo_duration_and_room_bounds(tmp_path):
    argv = ["live", "--port", "MOCK", "--db", str(tmp_path/"db"), "--demo-preset"]
    for i in range(4):
        argv.extend(["--room", f"B1-F1-R{i}"])
    a = gateway.arguments(argv)
    assert a.duration == 10800
    with pytest.raises(SystemExit):
        gateway.arguments(argv + ["--duration", "10801"])
    with pytest.raises(SystemExit, match="three"):
        gateway.capture(a, mock=gateway.MockSerial())


def reading(seq, gas=320):
    src = Source("test", True)
    event, = decode(src, [f"DATA,B1-F1-R1,{seq},25.0,50.0,{gas},1800\n".encode()])
    return Input(src, 2.*seq, event)


def test_checkpoint_preflight_counts_dead_and_pending(tmp_path):
    cfg = gateway.configuration(args(tmp_path, "--telemetry-every", "1"), "falling")
    with Runtime(cfg) as rt:
        rt.process(reading(1, 4095))
        adapter = Mock()
        adapter.send.side_effect = lambda m: Ack(m["idempotency_key"], False, False)
        rt.store.deliver(adapter, budget=1)
        saved = rt.store.db.execute("SELECT * FROM pending ORDER BY rowid").fetchall()
    demo = gateway.configuration(args(tmp_path, "--demo-preset"), "falling")
    with Runtime(demo) as rt:
        state = gateway.Capacity(rt, 3, 10., None, True, None).status
        assert (state["pending"], state["dead"], state["remaining_rows"]) == (3, 1, 74996)
        assert state["warnings"] == ["dead_rows_require_review"]
        assert state["planned_rows"] == 64800
        assert rt.store.db.execute("SELECT * FROM pending ORDER BY rowid").fetchall() == saved
    small = gateway.configuration(args(tmp_path, "--outbox-limit", "64803",
                                       "--telemetry-every", "1"), "falling")
    with Runtime(small) as rt:
        with pytest.raises(SystemExit, match="headroom"):
            gateway.Capacity(rt, 3, 10., 10800, False, None)
        assert rt.store.db.execute("SELECT * FROM pending ORDER BY rowid").fetchall() == saved


def test_rate_and_warning_without_console_timer(tmp_path, caplog):
    cfg = gateway.configuration(args(tmp_path, "--outbox-limit", "10",
                                     "--telemetry-every", "1"), "falling")
    with Runtime(cfg) as rt, caplog.at_level(logging.WARNING, logger="fireguard"):
        watch = gateway.Capacity(rt, 1, 0., None, False, None)
        for seq in range(1, 6):
            rt.process(reading(seq, 4095))
            watch.update(rt, 2.*seq)
        assert watch.status["observed_events_per_s"] == .8
        assert watch.status["estimated_offline_s"] == 2.5
        assert "insufficient_room_for_four_events" in caplog.text


def test_critical_overflow_stops_capture_with_warning(tmp_path, caplog):
    mock = gateway.MockSerial()
    mock.scripts = iter([[(i*2, f"DATA,B1-F1-R101,{i},25.0,50.0,{gas},1800\n".encode())
                          for i, gas in enumerate([320, 321, 322, 323, 4095], 1)]])
    a = args(tmp_path, "--outbox-limit", "4", "--telemetry-every", "1", "--monitor-seconds", "0")
    with pytest.raises(OverflowError):
        gateway.capture(a, mock=mock)
    assert "Outbox full" in caplog.text and "insufficient_room_for_four_events" in caplog.text
    assert (tmp_path/"session/incomplete.json").exists()
    with Runtime(gateway.configuration(a, "falling")) as rt:
        assert rt.store.counts() == {"pending": 4, "dead": 0}
        assert rt.health()["active"] == 0


def script(churn):
    for tick in range(5400):
        n = tick % 3
        gas = 320+n
        if not churn and 600 <= tick < 605:
            gas = 910+n
        if not churn and (605 <= tick < 610 or 2695 <= tick < 2705 or tick == 5399):
            gas = 4095
        missing = (tick >= 30 and tick % 2) if churn else (120 <= tick < 125 or 4000 <= tick < 4006)
        fields = "nan,nan,-1,-1" if missing else f"25.{n},55.{n},{gas},{1850+n}"
        yield tick*2, "".join(f"DATA,B1-F1-R{r},{tick+1},{fields}\n" for r in (1, 2, 3)).encode()
    yield 10800, b"synthetic end\n"


@pytest.mark.parametrize("churn", [False, True])
def test_three_hour_gateway_preset(tmp_path, monkeypatch, churn):
    # Exercise live argument handling with an injected, finite mock and no real port.
    a = gateway.arguments(["live", "--port", "MOCK", "--db", str(tmp_path/"db"),
                           "--room", "B1-F1-R1", "--room", "B1-F1-R2", "--room", "B1-F1-R3",
                           "--duration", "10800", "--optical", "falling", "--demo-preset",
                           "--monitor-seconds", "0"])
    mock = gateway.MockSerial()
    mock.scripts = iter([script(churn)])
    receiver = MockBackend(failures=1)
    monkeypatch.setattr(gateway, "MockBackend", lambda **kw: receiver)
    report = gateway.capture(a, mock=mock)
    assert report["counters"]["processed"] == 16200
    assert report["active"] == (0 if churn else 3)
    assert report["capacity"]["limit"] == 75000
    assert report["capacity"]["remaining_rows"] == 75000-report["pending"]
    with Runtime(gateway.configuration(a, "falling")) as rt:
        assert rt.health()["active"] == report["active"]
        keys = set(receiver.received)
        telemetry = sum(m["kind"] == "telemetry" for m in receiver.received.values())
        for key, body, checksum in rt.store.db.execute("SELECT id,body,checksum FROM pending"):
            msg = json.loads(body)
            assert key == msg["idempotency_key"] and fingerprint(body) == checksum
            assert key not in keys
            keys.add(key)
            telemetry += msg["kind"] == "telemetry"
        assert telemetry == 16200 and len(keys) == report["counters"]["envelopes"]
        assert report["dead"] == 0
        print("churn" if churn else "mixed", len(keys), report["pending"], len(receiver.received))
