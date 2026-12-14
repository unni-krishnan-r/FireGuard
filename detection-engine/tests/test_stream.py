from contextlib import closing
from unittest.mock import MagicMock

import pytest
import serial

from detection_engine.contract import Kind, MOD, Source
from detection_engine.continuity import Tracker
from detection_engine.sources import FAULTS, serial_chunks, simulate
from detection_engine.stream import Framer, ingest

SRC = Source("test", True)
LINE = b"DATA,B1-F1-R101,1,27.0,60.0,300,1800\n"


def test_fragments_and_recovery():
    stream = [b"\xff\n", LINE[:7], LINE[7:-1] + b"\r", b"\n" + LINE[:9],
              None, LINE, b"x" * 1024 + LINE, LINE]
    events = list(ingest(SRC, stream))
    assert [e.reason or e.kind for e in events] == [
        "decode", "accepted", "truncated", "disconnect", "accepted",
        "oversize", "accepted"]
    assert events[4].continuity == "duplicate"


def test_framer_bounded():
    f = Framer(32)
    assert list(f.feed(b"x" * 32)) == []
    assert len(f.buffer) == 32
    assert [e.reason for e in f.feed(b"x" * 100000)] == ["oversize"]
    assert not f.buffer
    assert list(f.feed(b"DATA,tail\nnext\r\n")) == ["next"]
    assert not list(f.finish())


def test_tracker_bounds_and_isolation():
    t = Tracker(capacity=3, window=4)
    for i in range(200):
        assert t.observe(SRC, str(i), 2) == ("first", 0)
    assert len(t.histories) == 3
    assert t.observe(Source("another", True), "199", 2)[0] == "first"
    assert t.observe(SRC, "199", 2)[0] == "duplicate"
    assert t.observe(SRC, "199", MOD // 2)[1] == MOD // 2 - 3
    history = t.histories[SRC, "199"]
    assert len(history.missing) == 4
    assert len(history.seen) <= 5
    assert t.observe(SRC, "199", 20)[0] == "out_of_order"


def test_late_fill_closes_hole():
    t = Tracker()
    assert [t.observe(SRC, "room", n)[0] for n in (600, 602, 601, 601, 603)] == [
        "first", "gap", "late_fill", "duplicate", "next"]
    assert not t.histories[SRC, "room"].missing


def test_invalid_does_not_advance_tracker():
    bad = LINE.replace(b",1,", b",2,").replace(b"300", b"5000")
    events = list(ingest(SRC, [LINE, bad, LINE.replace(b",1,", b",2,")]))
    assert [e.continuity for e in events] == ["first", "", "next"]


def mock_port(*reads):
    port = MagicMock()
    port.__enter__.return_value = port
    port.read.side_effect = reads
    return port


def test_serial_reconnect_and_cleanup():
    first = mock_port(LINE[:10], serial.SerialException("lost"))
    second = mock_port(b"", LINE[:8], LINE[8:], OSError("lost"))
    open_mock = MagicMock(side_effect=[first, second])
    events = list(ingest(SRC, serial_chunks("mock", retries=1, delay=0, opener=open_mock)))
    assert [e.reason or e.kind for e in events] == [
        "truncated", "disconnect", "accepted", "disconnect"]
    assert open_mock.call_count == 2
    open_mock.assert_called_with(port="mock", baudrate=115200, timeout=1.0)
    for port in (first, second):
        port.__exit__.assert_called_once()


def test_serial_open_failure_budget():
    opener = MagicMock(side_effect=serial.SerialException("offline"))
    assert list(serial_chunks("mock", retries=2, delay=0, opener=opener)) == [None] * 3
    assert opener.call_count == 3


def test_serial_early_close():
    port = mock_port(LINE)
    with closing(serial_chunks("mock", 9600, 0.2, opener=MagicMock(return_value=port))) as stream:
        assert next(stream) == LINE
    port.__exit__.assert_called_once()


@pytest.mark.parametrize("scenario", (*FAULTS, "mixed"))
def test_simulator(scenario):
    data = list(simulate(scenario=scenario))
    assert data == list(simulate(scenario=scenario))
    assert data != list(simulate(scenario=scenario, seed=99))
    events = list(ingest(SRC, data))
    clean = [e for e in events if e.reading and e.reading.room == "B1-F1-R102"]
    assert [e.continuity for e in clean] == ["first"] + ["next"] * 11
    assert all(e.reading.source.synthetic for e in clean)
    if scenario == "normal":
        assert len(events) == 24
        assert all(e.kind == Kind.ACCEPTED for e in events)


def test_cli(monkeypatch, capsys):
    from detection_engine.__main__ import main
    monkeypatch.setattr("sys.argv", ["demo"])
    main()
    output = capsys.readouterr().out
    for expected in ("Accepted records: 22", "Unavailable measurements: 8",
                     "Invalid records: 1", "Malformed records: 2",
                     "Disconnects: 1", "Continuity anomalies: 6"):
        assert expected in output


def test_simulated_restart_timing():
    stream = simulate(rooms=("B1-F1-R101",), scenario="restart", cycles=5, interval=150)
    events = list(ingest(SRC, stream))
    assert [e.reading.mq2_adc.value is None for e in events] == [
        False, True, True, True, False]


def test_mocked_pacing(monkeypatch):
    sleep = MagicMock()
    monkeypatch.setattr("detection_engine.sources.time.sleep", sleep)
    list(simulate(cycles=3, realtime=True, interval=0.25))
    assert sleep.call_count == 2
    sleep.assert_called_with(0.25)
