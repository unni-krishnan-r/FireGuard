"""Offline checks only. No COM access, operational inputs or device writes."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import sys

import pytest

from test_prepare_initial import stage, output, prepare_initial
from test_restart import KEYS, R, SRC, RestartRuntime, config, item, reply, wire
from detection_engine.runtime import Input

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    from section1_fixture import EnrollmentFixture
    import section1_capture as receiver
    import section1_reservation as reservation
    from section1_capture import observations
finally:
    sys.path.pop(0)


class Port:
    is_open = True
    baudrate, bytesize, parity, stopbits = 115200, 8, "N", 1
    xonxoff = rtscts = dsrdtr = False
    timeout = write_timeout = .1
    in_waiting = 0

    def __init__(self, greeting, ack, written):
        self.stream = BytesIO(greeting)
        self.ack = ack
        self.written = written
        self.calls = 0

    def read(self, n):
        data = self.stream.read(n)
        if not data:
            raise TimeoutError
        return data

    def write(self, packet):
        self.calls += 1
        if packet != b"FG3I"+bytes([1])*32:
            pytest.fail("unexpected synthetic fixture frame")
        self.stream = BytesIO(self.ack)
        return self.written


WAIT = b"FG3 WAIT\r\n"
STORED = b"FG3 STORED\r\n"


@pytest.mark.parametrize("greeting,ack,written,expected,calls", [
    (b"ets Jul 29 2019 12:21:46\r\n\r\nentry 0x400805f0\r\n"+WAIT, STORED, 36, True, 1),
    (b"FG3 HOLD\r\n"+WAIT, STORED, 36, False, 0),
    (b"unexpected\r\n"+WAIT, STORED, 36, False, 0),
    (b"FG3 WAIT\n", STORED, 36, False, 0),
    (b"x"*129+WAIT, STORED, 36, False, 0),
    (WAIT, STORED, 35, False, 1),
    (WAIT, b"", 36, False, 1),
    (WAIT, b"FG3 HOLD\r\n"+STORED, 36, False, 1),
])
def test_one_shot_fixture(tmp_path, greeting, ack, written, expected, calls):
    args = stage(tmp_path, operational=True) + output(tmp_path)
    assert prepare_initial.main([*args, "--authorize-operational"]) == 0
    port = Port(greeting, ack, written)
    fixture = EnrollmentFixture(port)
    options = dict(plan=tmp_path/"plan.json", bundle=tmp_path/"bundle", enrollment=tmp_path/"input.json",
                   trusted_minimum="41", approved_floor="42", pin_dir=tmp_path/"private",
                   authorize_initial=True, authorize_operational=True)
    assert prepare_initial.transfer_once(fixture, **options) is expected
    assert not prepare_initial.transfer_once(fixture, **options)
    assert port.calls == calls


def test_fixture_rejects_unbounded_or_dirty_port():
    for option, value in (("timeout", None), ("in_waiting", 1), ("xonxoff", True), ("write_timeout", 5)):
        port = Port(WAIT, STORED, 36)
        setattr(port, option, value)
        with pytest.raises(ValueError):
            EnrollmentFixture(port)


def single_room(path):
    cfg = config(path)
    return replace(cfg, binding=replace(cfg.binding, nodes=cfg.binding.nodes[:1]))


def test_reconciled_first_reservation(tmp_path, monkeypatch):
    binding = single_room(tmp_path/"unused").binding
    assert receiver.first_generation(tmp_path, binding) == 1
    (tmp_path/"working").mkdir()
    (tmp_path/"working/section1-before-capture.dpapi").touch()
    record = dict(binding=binding.public(), floor=2, inverse=2**64-3)
    monkeypatch.setattr(receiver._Protected, "read_bytes", lambda _: json.dumps(record).encode())
    assert receiver.first_generation(tmp_path, binding) == 3
    for key, value in (("inverse", 0), ("floor", True), ("binding", {})):
        saved = record[key]
        record[key] = value
        with pytest.raises(ValueError):
            receiver.first_generation(tmp_path, binding)
        record[key] = saved


def reserved_partition(floor, *, inverse=None, key=KEYS[R]):
    """Synthetic NVS partition for the release's single-chunk enrollment format."""
    import struct
    page = bytearray(b"\xff"*4096)
    struct.pack_into("<II", page, 0, 0xfffffffe, 1)
    struct.pack_into("<I", page, 28, reservation.crc(page[4:28]))
    index = 0

    def entry(ns, name, kind, value, payload=b""):
        nonlocal index
        span = 2 if payload else 1
        raw = bytearray(struct.pack("<BBBBI16s8s", ns, kind, span, 0, 0, name, value))
        struct.pack_into("<I", raw, 4, reservation.crc(raw[:4]+raw[8:]))
        offset = 64+32*index
        page[offset:offset+32+len(payload)] = raw+payload
        for i in range(index, index+span):
            page[32+i//4] &= ~(1 << (2*(i % 4)))
        index += span

    def blob(name, data):
        entry(1, name, 0x42, struct.pack("<HHI", len(data), 0, reservation.crc(data)), data)
        entry(1, name, 0x48, struct.pack("<IBB", len(data), 1, 0))

    entry(0, b"fireguard3", 1, b"\x01")
    blob(b"auth", key)
    blob(b"complete", b"\x01")
    if inverse is None:
        inverse = 2**64-1-floor
    blob(b"floor", struct.pack("<QQ", floor, inverse))
    return bytes(page)+b"\xff"*0x4000


def test_read_reserved_floor_rejects_wrong_key_damaged_record_and_bad_inverse():
    with pytest.raises(ValueError):
        reservation.read_floor(reserved_partition(3, inverse=0), KEYS[R])
    data = reserved_partition(3)
    assert reservation.read_floor(data, KEYS[R]) == (3, 2**64-4)
    with pytest.raises(ValueError):
        reservation.read_floor(data, bytes(32))
    with pytest.raises(ValueError):
        reservation.read_floor(data[:128]+bytes(32)+data[160:], KEYS[R])


def test_proof_timing_warmup_silence_and_reopen(tmp_path):
    cfg = single_room(tmp_path/"probe")
    with RestartRuntime(cfg, {R: KEYS[R]}) as rt:
        def stream():
            for n in range(1, 8):
                raw = wire(1, n, g=-1 if n == 2 else 310+n, ms=596000+n*2000)
                yield item(raw, 2*n)
                yield item(reply(rt.requests()[0], raw), 2*n+.02)
            yield Input(SRC, 30, silent_room=R)
        rows = list(observations(rt, stream(), 1))
        assert rows[1]["fields"]["mq2_adc"] is None
        assert [r["consecutive_full_samples"] for r in rows[:-1]] == [0,0,1,2,3,4,5]
        assert all(r["room"] == R and r["proof_ms"] == 20 for r in rows[:-1])
        assert rows[-1]["health"] == "OFFLINE" and "fields" not in rows[-1]
        count = rt.health()["outstanding"]
    with RestartRuntime(cfg, {R: KEYS[R]}) as rt:
        assert rt.gate.heads[R].seq == 7 and rt.health()["outstanding"] == count


def test_unexpected_generation_stops_before_challenge(tmp_path):
    with RestartRuntime(single_room(tmp_path/"hold"), {R: KEYS[R]}) as rt:
        with pytest.raises(RuntimeError, match="unexpected generation"):
            list(observations(rt, [item(wire(2, 1), 1)], 1))
        assert not rt.gate.heads and not rt.health()["outstanding"]


@pytest.mark.parametrize("finish", [False, True])
def test_bounded_capture_reopens_and_refuses_replacement(tmp_path, monkeypatch, capsys, finish):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    working = tmp_path/"FireGuard/private/C3D-ESP1/working"
    working.mkdir(parents=True)
    binding = single_room(tmp_path/"unused").binding
    monkeypatch.setattr(receiver, "registration", lambda _: (binding, {R: KEYS[R]}))
    monkeypatch.setattr(receiver, "LocalViewerRuntime", RestartRuntime)
    monkeypatch.setattr(receiver, "ports", lambda: [dict(vid=0x10c4, pid=0xea60, device="MOCK")])
    monkeypatch.setattr(sys, "argv", ["probe", "--verified-gateway-port", "MOCK", "--generation", "1"]
                        + (["--finish-on-five"] if finish else []))

    def inputs(cfg, port, source, rooms, *, opener, outbound, origin, status):
        assert source.synthetic and port == "MOCK"
        status("connected")
        for n in range(1, 6):
            packet = wire(1, n, g=310+n, ms=600000+n*2000)
            yield item(packet, n*2)
            yield item(reply(outbound()[0], packet), n*2+.03)
        assert not finish
        yield Input(SRC, 900, silent_room=R)
        pytest.fail("reader exceeded duration")

    monkeypatch.setattr(receiver, "serial_inputs", inputs)
    receiver.main()
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[0]["environment"] == "synthetic"
    assert rows[-1]["reopen_verified"] and rows[-1]["five_full_samples"]
    assert rows[-1]["verified_count"] == 5 and rows[-1]["generation"] == 1
    assert rows[-1]["retained"] >= 5 and rows[-1]["last_sequence"] == 5
    with pytest.raises(ValueError):
        receiver.main()
