"""H5.3-A. Disposable FG3 stores and a memory-only transport, never a live port."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_generation_recovery import site, keys, responses

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import gateway_diagnostic as diag
    import pilot_start
finally:
    sys.path.pop(0)

BOOT = (b"ets Jul 29 2019 12:21:46\r\n\r\nrst:0x1 (POWERON_RESET),boot:0x3 "
        b"(DOWNLOAD_BOOT(UART0/UART1/SDIO_REI_REO_V2))\r\nwaiting for download\r\n")
SYNC = b"\x01\x08\x04\x00\x07\x07\x12\x20" + bytes(4)
MAC = bytes(range(6))
IMAGE = b"fixture image"
MERGED = b"Z"*65536


class FatalError(Exception):
    pass


@pytest.fixture
def bench(site, monkeypatch, capsys):
    b = SimpleNamespace(at=0., boot=[BOOT[:43], BOOT[43:]], passive=[], events=[], replies=[SYNC],
                        station=MAC, encrypted=False, bad_image=False, queued=0, handles=[],
                        late=False, short_write=False)
    b.adapter = SimpleNamespace(device="COM99", serial_number="private", location="test",
                                vid=0x10c4, pid=0xea60)
    monkeypatch.setattr(diag.list_ports, "comports", lambda: [b.adapter])
    monkeypatch.setattr(diag,"sys",SimpleNamespace(stdin=sys.stdin,stdout=SimpleNamespace(isatty=lambda:True)))
    responses(monkeypatch, "H5.3-B ISOLATED ESP-M COM99", "ONE MANUAL EN")

    def advance(n):
        b.at += n
        if b.late and n == .05:
            b.queued = 1
    monkeypatch.setattr(diag, "time", SimpleNamespace(monotonic=lambda:b.at, sleep=advance))

    def opened(device):
        assert (device.port,device.baudrate,device.bytesize,device.parity,device.stopbits)==("COM99",115200,8,"N",1)
        assert not any((device.dtr,device.rts,device.xonxoff,device.rtscts,device.dsrdtr))
        b.events.append("open")
        b.handles.append(device)

    def receive(device, size):
        chunks = b.passive if b.at < 8 else b.boot
        advance(.1)
        return chunks.pop(0) if chunks else b""

    def write(device, data):
        assert b.handles == [device] and b.at >= 8.4
        b.events.append("sync")
        return len(data) - int(b.short_write)

    port = diag.serial.Serial
    monkeypatch.setattr(port, "open", opened)
    monkeypatch.setattr(port, "read", receive)
    monkeypatch.setattr(port, "write", write)
    monkeypatch.setattr(port, "in_waiting", property(lambda _:b.queued))
    monkeypatch.setattr(port, "close", lambda device: b.events.append("close") if device in b.handles else None)

    class ROM:
        secure_download_mode = False
        sync_stub_detected = False

        def __init__(self, device, baud):
            assert b.handles == [device] and baud == 115200
            self.device = device

        def sync(self):
            self.device.write(b"sync")
            self.packet = b.replies.pop(0)
            if self.packet is None:
                raise FatalError("No serial data received.")
            if self.packet == "late":
                advance(5)
                self.device.read(1)
            if isinstance(self.packet, Exception):
                raise self.packet
            for _ in range(8):
                self.read()

        def read(self):
            return self.packet

        def read_mac(self):
            b.events.append("mac")
            return b.station

        def get_chip_revision(self): return 301
        def get_chip_description(self): return "ESP32-D0WD-V3"
        def get_flash_encryption_enabled(self): return b.encrypted
        def get_secure_boot_enabled(self): return False
        def flash_id(self): return 22 << 16

        def flash_set_parameters(self, capacity):
            assert capacity == 4194304

        def flash_md5sum(self, start, length):
            b.events.append((start,length))
            data = IMAGE if start==65536 else MERGED[start:start+length]
            return hashlib.md5(b"other" if b.bad_image else data).hexdigest()

    def attach(rom):
        print("private esptool message")
        b.events.append("attach")

    b.rom = ROM
    monkeypatch.setattr(diag,"loader",lambda _: (SimpleNamespace(attach_flash=attach),ROM))
    monkeypatch.setattr(diag.recovery,"gateway_inputs",lambda _: (MAC.hex(":"),IMAGE,MERGED))
    b.before = site.state()
    b.files = lambda: {f.name:f.read_bytes() for f in site.work.iterdir()}
    original = b.files()
    b.run = lambda: diag.run(site.root,site.usb.binding,keys,b.before)
    b.snapshot = Mock(wraps=diag.recovery.snapshot)
    monkeypatch.setattr(diag.recovery,"snapshot",b.snapshot)
    yield b
    assert b.files()==original


def test_pilot_dispatch_only(bench, site, monkeypatch):
    private = site.root.parent
    plan = json.loads((private/"commission.json").read_text())
    plan.update(project="fireguard-2027",location="asia-south1",ledger=str(private/"project-quota.sqlite"))
    plan["binding"]["destination"]="fireguard-2027/asia-south1"
    (private/"commission.json").write_text(json.dumps(plan))
    (private/"viewer.json").write_text(json.dumps({"session":{"binding":plan["binding"]}}))
    monkeypatch.setattr(pilot_start,"registration",diag.recovery.registration)
    monkeypatch.setattr(sys,"argv",["pilot","diagnose-gateway"])
    monkeypatch.setattr(pilot_start,"preflight",lambda *_:pytest.fail("cloud"))
    monkeypatch.setattr(pilot_start.room_monitor,"main",lambda:pytest.fail("receiver"))
    monkeypatch.setattr(pilot_start.room_monitor,"mounted_port",lambda *_:pytest.fail("mounted guard"))
    monkeypatch.setenv("FIREGUARD_COMMISSION","unused")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT","unused")
    bench.snapshot.side_effect = None
    bench.snapshot.return_value = bench.before
    run = Mock()
    monkeypatch.setattr(diag,"run",run)
    pilot_start.main()
    run.assert_called_once_with(site.root,site.usb.binding,keys,bench.before)
    assert not bench.handles


def test_success_and_silent_retries(bench,capsys):
    bench.replies = [None,None,SYNC]
    bench.run()
    assert bench.events == ["open","sync","sync","sync","mac","attach","mac",
                            (0,0x9000),(0xe000,0x2000),(65536,len(IMAGE)),"mac","close"]
    bench.snapshot.assert_called_once()
    out = capsys.readouterr().out
    assert "request 3" in out and "checkpoints unchanged" in out and "pinned application verified" in out
    assert "private" not in out and MAC.hex(":") not in out


@pytest.mark.parametrize("phase,data,reason",[
    ("passive",b"[RX] ready=1 private","Application"),
    ("passive",BOOT,"Unexpected download"),
    ("passive",b"private","Ambiguous"),
    ("boot",b"","No serial bytes"),
    ("boot",b"boot:0x13 (SPI_FAST_FLASH_BOOT) private","Application"),
    ("boot",BOOT+b"[INIT] Gateway private","Application"),
    ("boot",BOOT+BOOT,"Ambiguous"),
    ("boot",BOOT.replace(b"0x3 ",b"0x13 "),"Ambiguous"),
    ("boot",BOOT.replace(b"0x3 ",b"0xb "),"Ambiguous"),
    ("boot",b"waiting for download\r\n","Ambiguous"),
    ("boot",BOOT[:-6],"Ambiguous"),
    ("boot",b"\xffprivate","Corrupt"),
    ("boot",b"A"*1100,"excessive"),
])
def test_fail_closed_before_sync(bench,phase,data,reason,capsys):
    setattr(bench,phase,[data])
    with pytest.raises(diag.InspectionHold,match=reason) as error:
        bench.run()
    assert bench.events == ["open","close"]
    bench.snapshot.assert_called_once()
    out = capsys.readouterr().out
    assert "private" not in str(error.value)+out and "verified" not in out
    if phase=="passive":
        assert "NOW hold" not in out


@pytest.mark.parametrize("replies,expected",[
    ([None]*3,"three silent"),
    ([b"corrupt private"],"Invalid ROM"),
    ([SYNC[:4]+bytes(8)],"stub"),
    ([SYNC[:8]+b"\x01\x00\x00\x00"],"Invalid ROM"),
    ([FatalError("Invalid head of packet private")],"esptool FatalError"),
    ([TimeoutError("private")],"I/O failure"),
    (["late"],"deadline"),
])
def test_sync_limits(bench,replies,expected,capsys):
    bench.replies = list(replies)
    with pytest.raises(diag.InspectionHold,match=expected) as error:
        bench.run()
    assert bench.events == ["open"]+["sync"]*len(replies)+["close"]
    assert "private" not in str(error.value)+capsys.readouterr().out
    bench.snapshot.assert_called_once()


@pytest.mark.parametrize("attr,value,reason",[
    ("station",bytes(6),"station identity"),("encrypted",True,"security flags"),
    ("bad_image",True,"pinned application")])
def test_verification_holds(bench,attr,value,reason,capsys):
    setattr(bench,attr,value)
    with pytest.raises(diag.InspectionHold,match=reason):
        bench.run()
    assert bench.events[-1]=="close" and bench.events.count("sync")==1
    if attr!="bad_image":
        assert "attach" not in bench.events
    bench.snapshot.assert_called_once()
    assert "verified" not in capsys.readouterr().out


@pytest.mark.parametrize("case",["duplicate","absent","swapped","decline","cancel","incident"])
def test_guards_before_open(bench,monkeypatch,case):
    if case=="incident":
        bench.before=replace(bench.before,local=replace(bench.before.local,incident=True))
    elif case in ("decline","cancel"):
        responses(monkeypatch,"H5.3-B ISOLATED ESP-M COM99" if case=="cancel" else "no","no")
    else:
        other=SimpleNamespace(**vars(bench.adapter))
        other.serial_number="different"
        seq=iter({"duplicate":[[bench.adapter,other]],"absent":[[]],"swapped":[[bench.adapter],[other]]}[case])
        monkeypatch.setattr(diag.list_ports,"comports",lambda:next(seq))
    with pytest.raises(diag.InspectionHold):
        bench.run()
    assert not bench.handles


@pytest.mark.parametrize("failed",[False,True])
def test_checkpoint_difference_overrides_device_result(bench,failed,capsys):
    bench.snapshot.side_effect=lambda *_:replace(bench.before,records=bench.before.records+1)
    if failed:
        bench.boot=[]
    with pytest.raises(diag.InspectionHold,match="checkpoint comparison"):
        bench.run()
    assert bench.events[-1]=="close"
    out=capsys.readouterr().out
    assert "checkpoints unchanged" not in out and "verified" not in out


def test_interrupt_closes_and_rechecks_both_profiles(bench, monkeypatch):
    def interrupt(*args):
        raise KeyboardInterrupt
    monkeypatch.setattr(diag.serial.Serial, "read", interrupt)
    with pytest.raises(KeyboardInterrupt):
        bench.run()
    assert bench.events == ["open", "close"]
    bench.snapshot.assert_called_once()


@pytest.mark.parametrize("failure,reason", [("late", "Unexpected bytes"), ("short_write", "Incomplete")])
def test_no_resend_on_transport_ambiguity(bench, failure, reason):
    setattr(bench, failure, True)
    bench.replies = [None, SYNC]
    with pytest.raises(diag.InspectionHold, match=reason):
        bench.run()
    assert bench.events == ["open", "sync", "close"]
    bench.snapshot.assert_called_once()


def test_unplug_after_passive_listen_withholds_reset_instruction(bench, monkeypatch, capsys):
    monkeypatch.setattr(diag.list_ports, "comports", lambda: [bench.adapter] if bench.at < 8 else [])
    with pytest.raises(diag.InspectionHold, match="CP210x"):
        bench.run()
    assert "NOW hold" not in capsys.readouterr().out
    assert bench.events == ["open", "close"]
    bench.snapshot.assert_called_once()
