"""Disposable H5.3-H bench, no protected inputs, network or physical serial access."""
from contextlib import closing, nullcontext
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

from detection_engine.contract import Event, Kind
from detection_engine.local_view import Projection
from detection_engine.proof import Cursor, DATA, mac
from detection_engine.runtime import Input
from test_generation_recovery import site
from test_section1 import reserved_partition

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import h53_local as host
    import h53_recovery as review
    import room_monitor
finally:
    sys.path.pop(0)


ROOM = "B1-F1-R101"
STATION = bytes.fromhex("020000000003")
OLD, FRESH = bytes([41])*32, bytes([42])*32
WAIT = b"FG3 REKEY WAIT\r\n"
ACK = b"FG3 REKEY STORED\r\n"


class Fixture:
    is_open = True
    baudrate, bytesize, parity, stopbits = 115200, 8, "N", 1
    dtr = rts = dsrdtr = xonxoff = rtscts = False
    timeout = write_timeout = .1
    in_waiting = 0
    written = 36
    calls = 0
    greeting, ack = WAIT, ACK

    def boot(self):
        self.rx = io.BytesIO(b"ets Jul 29 2019 12:21:46\r\n"+self.greeting)
        return True

    def read(self, length):
        data = self.rx.read(length)
        if not data:
            raise TimeoutError("private data")
        return data

    def write(self, packet):
        self.calls += 1
        self.packet = packet
        assert packet == b"FG3R"+FRESH
        self.rx = io.BytesIO(self.ack)
        if self.written is None:
            raise OSError("private data")
        return self.written


class ROM:
    IS_STUB = sync_stub_detected = secure_download_mode = False
    station = STATION
    image = b"temporary"
    nvs = reserved_partition(104, key=OLD)
    encrypted = False

    def read_mac(self): return self.station
    def get_chip_revision(self): return 301
    def get_chip_description(self): return "ESP32-D0WD-V3"
    def get_flash_encryption_enabled(self): return self.encrypted
    def get_secure_boot_enabled(self): return False
    def flash_id(self): return 22 << 16
    def flash_set_parameters(self, size): assert size == 4194304

    def read_flash(self, start, length):
        assert (start, length) == (0x9000, 0x5000)
        return self.nvs

    def flash_md5sum(self, start, length):
        data = {0x9000: self.nvs, 0x10000: self.image}.get(start, bytes(length))
        return hashlib.md5(data[:length]).hexdigest()


@pytest.fixture
def trial(site, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected hardware, reservation or production path")
    monkeypatch.setattr(room_monitor, "ports", forbidden)
    monkeypatch.setattr(room_monitor.serial.Serial, "open", forbidden)
    monkeypatch.setattr(room_monitor, "commissioned", forbidden)
    monkeypatch.setattr(host.recovery, "authorize", forbidden)
    before = site.state()
    pin = replace(before.pinned, nodes=((ROOM,"ESP1"),))
    prior = replace(before, pinned=pin, local=replace(before.local,
                    head=Cursor(74, bytes([5])*16, 106, bytes(16))))
    local = replace(pin, destination=None, relay=None,
                    acquisition_id="cafd0bac-0821-444a-ae5e-d3b32df2e265",
                    demo_id="1befddc9-814d-4b02-b074-24ad0aa5e52a")
    profile = review.Candidate(local, FRESH, OLD, STATION.hex(":"), bytes(65536),
                               b"temporary", b"producer", prior)
    b = SimpleNamespace(port=Fixture(), rom=ROM(), state=prior, messages=[],
                        tool=SimpleNamespace(attach_flash=lambda rom: None))
    b.rom._port = b.port
    b.run = host.Replacement(profile, tmp_path, lambda:b.state)
    b.transfer = lambda **kw:b.run.transfer_once(b.rom, b.tool, b.port, prompt_boot=b.port.boot,
                                                **dict({"approved":True,"independent_floor":104}, **kw))
    def verified():
        b.transfer()
        b.rom.nvs = reserved_partition(104, key=FRESH)
        b.run.verify_transition(b.rom, b.tool)
        b.rom.image = b"producer"
    b.verified = verified
    b.start = lambda stream, **kw:b.run.first_local(
        b.rom, b.tool, stream=stream, report=b.messages.append,
        **dict({"independent_floor":104, "approve":lambda phrase:phrase}, **kw))
    yield b
    assert site.state() == before


def data(rt, seq=1, generation=105, boot=b"b"*16, key=FRESH):
    body = DATA.pack(b"FG3D", ROOM.encode(), seq, 25., 50., 300, 1800, seq*2000, generation, boot)
    return packet(rt, body, key, seq*2.)


def packet(rt, body, key, at):
    return Input(rt.cfg.binding.source, at, Event(Kind.DIAGNOSTIC,"FG3"),
                 raw="DATA3,"+(body+mac(key, body)).hex())


def valid(rt, origin):
    assert rt.cfg.mode == "rule" and not rt.cfg.binding.destination and not rt.cfg.binding.relay
    assert not rt.delivery and not rt.publisher and not rt.gate.heads
    for n in range(1,6):
        yield data(rt, seq=n)
        request, = rt.requests()
        raw = bytes.fromhex(request[5:].decode())
        assert raw[:4] == b"FG3Q" and raw[-16:] == mac(FRESH, raw[:-16])
        yield packet(rt, b"FG3P"+raw[4:-16], FRESH, n*2+.02)


def test_complete_disposable_run_and_closed_store(trial, capsys, monkeypatch):
    trial.verified()
    assert trial.port.calls == 1 and trial.port.packet == bytes(36)
    trial.start(valid)
    messages = [json.loads(line) for line in trial.messages if line.startswith("{")]
    assert [v["seq"] for v in messages] == [1,2,3,4,5]
    assert messages[-1]["room"] == ROOM and messages[-1]["verified"] == 5
    assert "private data" not in capsys.readouterr().out
    work = trial.run.directory
    # The synthetic input advanced ten seconds without waiting on a real clock.
    with monkeypatch.context() as clock:
        clock.setattr(host.recovery, "time", SimpleNamespace(time=lambda: time.time()+20))
        check = host.recovery.checkpoint(work, trial.run.profile.local, {ROOM:FRESH})
    assert (check.head.generation,check.head.seq) == (105,5)
    with pytest.raises(host.InspectionHold):
        trial.start(valid)


def test_serial_framing_and_existing_local_view(trial, monkeypatch):
    trial.verified()
    views = []
    monkeypatch.setattr(room_monitor, "ports", lambda: [dict(device="MOCK", vid=0x10c4, pid=0xea60)])

    def viewer(rt):
        view = Projection(rt)
        def update():
            view.due = 0
            view.update()
            views.append(json.loads(view.data))
        return nullcontext((None, update))

    def stream(rt, origin):
        def chunks(port, baud, *args, outbound, **options):
            assert (port, baud) == ("MOCK", 115200)
            yield data(rt, key=OLD).raw.encode()+b"\n"
            assert not list(outbound())
            yield b"[RX] ready=1 channel_target=6 queued=1 rejected=0 bad=0 unknown=0 mismatch=0 overflow=0\r\n"
            frame = data(rt).raw.encode()
            yield frame[:12]
            yield frame[12:]+b"\n"
            challenge, = outbound()
            raw = bytes.fromhex(challenge[5:].decode())
            yield packet(rt,b"FG3P"+raw[4:-16],FRESH,2.02).raw.encode()+b"\n"
        monkeypatch.setattr(room_monitor, "serial_chunks", chunks)
        with closing(room_monitor.inputs(rt, origin, "MOCK")) as events:
            for item in events:
                yield item
                if rt.counts["fg3_verified"]:
                    return

    trial.start(stream, viewer=viewer)
    assert views[-1]["session"]["binding"] == trial.run.profile.local.public()
    assert views[-1]["gateway"] == "MainUnit connected" and views[-1]["receipts"]


def test_failure_also_checks_predecessor(trial):
    trial.verified()
    def changed(rt, origin):
        trial.state = replace(trial.state, records=2)
        yield Input(rt.cfg.binding.source, 0, Event(Kind.DISCONNECT))
    with pytest.raises(host.InspectionHold, match="predecessor comparison"):
        trial.start(changed)


def test_drop_link_never_reconnects(trial):
    trial.verified()
    def dropped(rt, origin):
        yield Input(rt.cfg.binding.source, 0, Event(Kind.DISCONNECT))
        pytest.fail("reconnect")
    with pytest.raises(host.InspectionHold, match="Gateway disconnected"):
        trial.start(dropped)


def test_draft_pin_and_inactive_status(tmp_path, monkeypatch):
    manifest = tmp_path/"manifest.json"
    manifest.write_text("{}")
    with pytest.raises(ValueError):
        review._package(tmp_path)
    manifest.write_text(json.dumps(dict(authorization=True, prior_history="unresolved",
                                        observed_prior_floor=104, images={}, files={})))
    monkeypatch.setattr(review, "MANIFEST", hashlib.sha256(manifest.read_bytes()).hexdigest())
    with pytest.raises(ValueError):
        review._package(tmp_path)


def test_restrict_bench_loader_timeouts_on_same_handle(trial):
    trial.port.write_timeout = 1
    trial.transfer()
    assert trial.rom._port is trial.port and trial.port.write_timeout == .25
    assert trial.port.calls == 1


@pytest.mark.parametrize("fault", ["no_boot", "port_swap", "stale", "timeout"])
def test_hold_before_disclosing_candidate(trial, fault):
    def boot():
        trial.port.boot()
        if fault == "port_swap":
            trial.rom._port = Fixture()
        if fault == "stale":
            trial.state = replace(trial.state, records=2)
        if fault == "timeout":
            trial.port.timeout = None
        return fault != "no_boot"
    with pytest.raises(ValueError):
        trial.run.transfer_once(trial.rom, trial.tool, trial.port, prompt_boot=boot,
                                approved=True, independent_floor=104)
    assert trial.port.calls == 0 and (trial.run.directory/"attempt.dpapi").exists()


@pytest.mark.parametrize("ticks", [(0,121), (0,119,181)])
def test_expired_first_boot_consent(trial, monkeypatch, ticks):
    trial.verified()
    monkeypatch.setattr(host, "time", SimpleNamespace(monotonic=iter(ticks).__next__))
    with pytest.raises(ValueError):
        trial.start(valid)
    assert not (trial.run.directory/"first-local.dpapi").exists()


@pytest.mark.parametrize("fault",["approval","floor","key","station","image","stub","encryption",
                                   "supply","waiting","other_port","changed","old_key","same_id","incident"])
def test_no_transfer_if_preconditions_fail(trial, fault):
    b = trial
    options = {}
    p = b.run.profile
    if fault == "approval": options["approved"] = False
    if fault == "floor": options["independent_floor"] = 103
    if fault == "key": b.rom.nvs = reserved_partition(104,key=FRESH)
    if fault == "station": b.rom.station = bytes(6)
    if fault == "image": b.rom.image = b"producer"
    if fault == "stub": b.rom.IS_STUB = True
    if fault == "encryption": b.rom.encrypted = True
    if fault == "supply": b.port.rts = True
    if fault == "waiting": b.port.in_waiting = 1
    if fault == "other_port": b.rom._port = Fixture()
    if fault == "changed": b.state = replace(b.state, floor=105)
    if fault == "old_key": b.run = replace(b.run, profile=replace(p,key=OLD))
    if fault == "same_id":
        b.run = replace(b.run, profile=replace(p,local=replace(p.local,demo_id=b.state.pinned.demo_id)))
    if fault == "incident":
        b.state = replace(b.state,local=replace(b.state.local,incident=True))
        b.run = replace(b.run,profile=replace(p,predecessor=b.state))
    with pytest.raises(host.InspectionHold):
        b.transfer(**options)
    assert b.port.calls == 0 and not b.run.directory.exists()


@pytest.mark.parametrize("attr,value,writes",[
    ("greeting",b"FG3 WAIT\r\n",0), ("greeting",b"FG3 HOLD\r\n"+WAIT,0),
    ("greeting",b"private data\r\n",0), ("written",35,1), ("written",None,1),
    ("ack",b"",1), ("ack",b"FG3 STORED\r\n",1), ("ack",b"FG3 HOLD\r\n",1)])
def test_one_shot_holds_survive_reopen(trial, attr, value, writes, capsys):
    setattr(trial.port,attr,value)
    with pytest.raises(host.InspectionHold) as exc:
        trial.transfer()
    assert "private data" not in str(exc.value)+capsys.readouterr().out
    trial.run = replace(trial.run)
    with pytest.raises(host.InspectionHold):
        trial.transfer()
    assert trial.port.calls == writes
    if writes:
        assert trial.port.packet == bytes(36)
    assert (trial.run.directory/"attempt.dpapi").exists()
    assert not (trial.run.directory/"acknowledged.dpapi").exists()
    with pytest.raises(host.InspectionHold):
        trial.run.verify_transition(trial.rom,trial.tool)


@pytest.mark.parametrize("key,floor", [(OLD,104),(FRESH,103),(FRESH,105)])
def test_ack_is_not_readback(trial,key,floor):
    trial.transfer()
    trial.rom.nvs = reserved_partition(floor,key=key)
    with pytest.raises(host.InspectionHold):
        trial.run.verify_transition(trial.rom,trial.tool)
    assert not (trial.run.directory/"readback.dpapi").exists()


@pytest.mark.parametrize("fault",["not_installed","missing","changed_floor","wrong_approval","changed_profile"])
def test_producer_must_be_verified_twice(trial, fault):
    trial.verified()
    if fault == "not_installed": trial.rom.image = b"temporary"
    if fault == "missing": (trial.run.directory/"readback.dpapi").unlink()
    def approve(phrase):
        if fault == "changed_floor": trial.rom.nvs = reserved_partition(105,key=FRESH)
        if fault == "changed_profile": trial.state = replace(trial.state,records=2)
        return "no" if fault=="wrong_approval" else phrase
    with pytest.raises(ValueError):
        trial.start(valid,approve=approve)
    assert not list(trial.run.directory.glob("section1-fg3.*"))


@pytest.mark.parametrize("case",["prior","other","retired","later","replay","wrong_proof","no_proof"])
def test_no_new_commit_for_invalid_input(trial,case):
    trial.verified()
    def invalid(rt, origin):
        if case == "prior": yield data(rt,boot=trial.state.local.head.boot)
        if case == "other": yield data(rt,boot=trial.state.wireless.head.boot)
        if case == "retired": yield data(rt,generation=104)
        if case == "later": yield data(rt,generation=106)
        if case == "replay": yield data(rt,key=OLD)
        if case in ("wrong_proof","no_proof"):
            yield data(rt)
            challenge, = rt.requests()
            if case=="no_proof": return
            yield packet(rt,b"FG3P"+bytes.fromhex(challenge[5:].decode())[4:-16],OLD,2.02)
        pytest.fail("unexpected continuation")
    with pytest.raises(ValueError):
        trial.start(invalid)
    assert not any(line.startswith("{") for line in trial.messages)
    with pytest.raises(host.InspectionHold):
        trial.start(valid)
