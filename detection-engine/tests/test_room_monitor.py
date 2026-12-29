"""Exercise the monitor through the same byte-stream boundary as MainUnit."""
from contextlib import closing
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

from test_restart import KEYS, R, reply, wire
from test_fg3_commission import setup_cfg
from detection_engine.fg3_receipts import LocalViewerRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import room_monitor as app
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("case", ["slow", "ambiguous", "absent", "expired"])
def test_gateway_enumeration_after_cable_move(monkeypatch, case):
    elapsed = [0.]
    def sleep(seconds):
        elapsed[0] += seconds
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: elapsed[0], sleep=sleep))
    def inventory():
        rows = [dict(device="COM4", vid=None, pid=None)]
        if case == "ambiguous" or case == "slow" and elapsed[0] >= 2:
            rows.append(dict(device="COM12", vid=0x10c4, pid=0xea60))
        if case == "ambiguous":
            rows.append(dict(device="COM13", vid=0x10c4, pid=0xea60))
        return rows
    monkeypatch.setattr(app, "ports", inventory)
    monkeypatch.setattr(app, "open_gateway", lambda *_: pytest.fail("serial opened"))
    if case == "slow":
        assert app.wait_for_gateway(300) == "COM12" and elapsed[0] == 2
    else:
        with pytest.raises(ValueError, match="expired" if case == "expired" else "gateway hold"):
            app.wait_for_gateway(1 if case == "expired" else 300)
        assert elapsed[0] == {"ambiguous": 0, "absent": 15, "expired": 1}[case]


@pytest.mark.parametrize("channel", [1, 6, 11, 13])
def test_monitor_requires_gateway_and_proof(tmp_path, monkeypatch, channel):
    cfg = setup_cfg(tmp_path/"room.sqlite")
    sample = wire(1, 1, t=66)

    def chunks(port, *args, outbound, **kwargs):
        assert port == "MOCK"
        yield b"[DHT22] One or more channels unavailable\nDATA3,"+sample.hex().encode()+b"\n"
        assert not outbound()
        heartbeat = "[RX] ready=1 channel_target={} queued=1 rejected=0 bad=0 unknown=0 mismatch=0 overflow=0\r\n"
        for invalid in (0, 14, 99):
            yield heartbeat.format(invalid).encode()+b"DATA3,"+sample.hex().encode()+b"\n"
            assert not outbound()
        yield heartbeat.format(channel).encode()
        yield b"DATA3,"+sample.hex().encode()+b"\n"
        challenge, = outbound()
        assert not rt.gate.heads
        proof = reply(challenge, sample)
        yield b"DATA3,"+proof.hex().encode()+b"\n"
        yield None

    monkeypatch.setattr(app, "ports", lambda: [dict(vid=0x10c4, pid=0xea60, device="MOCK")])
    monkeypatch.setattr(app, "serial_chunks", chunks)

    def bounded(items):
        for item in items:
            yield item
            if item.event and item.event.kind == app.Kind.DISCONNECT:
                return

    with LocalViewerRuntime(cfg, KEYS) as rt, closing(app.inputs(rt, 0)) as stream:
        messages = []
        app.consume(rt, bounded(stream), 1, None, report=messages.append)
        receipt, = [json.loads(message) for message in messages if message.startswith("{")]
        assert receipt["verified"] == receipt["seq"] == 1 and receipt["room"] == R
        assert rt.counts["fg3_verified"] == 1
        assert rt.connection == "disconnected"
    with LocalViewerRuntime(cfg, KEYS) as rt:
        assert rt.gate.heads[R].seq == 1 and rt.health()["active"] == 1
