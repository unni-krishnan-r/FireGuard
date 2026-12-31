"""H5.3-I disposable ROM, host, UART, gateway and detector. No serial or service."""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
import hashlib
import io
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

from detection_engine.binding import Binding
from detection_engine.contract import Kind, Event
from detection_engine.proof import DATA, mac
from detection_engine.runtime import Input
from test_section1 import reserved_partition

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import esp2_local as app
    import esp2_release as rel
    from section1_reservation import read_floor
    import section1_capture
finally:
    sys.path.pop(0)

KEY = b"t"*32
OLD = b"o"*32
STATION, GW = "02:00:00:00:00:03", "02:00:00:00:00:04"
ADAPTER = ("TEST", "serial", "location")
IMAGES = {"InitialEnroll":b"\xe9FG3 WAIT"+b"i"*5500, "MainUnit":b"\xe9[RX] ready=DATA3,",
          "Room1":b"\xe9"+b"r"*9123}
EMPTY = b"\xff"*rel.SIZE


class ROM:
    IS_STUB = sync_stub_detected = False
    FLASH_WRITE_SIZE, FLASH_SECTOR_SIZE = 1024, 4096
    def __init__(self, station, data=EMPTY):
        self.station, self.data = station, bytearray(data)
        self._port = SimpleNamespace(in_waiting=0, dtr=False, rts=False, baudrate=115200,
            is_open=True, bytesize=8, parity="N", stopbits=1, xonxoff=False, rtscts=False,dsrdtr=False)
        self.calls = []
    def read_mac(self):
        return bytes.fromhex(self.station.replace(":",""))
    def flash_md5sum(self, start, size):
        return hashlib.md5(self.data[start:start+size]).hexdigest()
    def read_flash(self, start, size):
        return bytes(self.data[start:start+size])
    def get_erase_size(self, start, size):
        return size
    def flash_begin(self, size, offset, logging):
        assert offset == app.APP and size%4096 == 0 and offset+size<=app.END
        self.calls.append((offset,size))
        return size//1024
    def flash_block(self, data, n):
        start = app.APP+1024*n
        self.data[start:start+1024] = data


@pytest.fixture
def lab(monkeypatch,tmp_path):
    def forbidden(*args,**kwargs):
        pytest.fail("physical or production access")
    monkeypatch.setattr(app.diag.serial.Serial,"open",forbidden)
    monkeypatch.setattr(app.diag.list_ports,"comports",forbidden)
    monkeypatch.setattr(app.monitor,"commissioned",forbidden)
    monkeypatch.setattr(app.diag,"adapter",lambda:ADAPTER)
    monkeypatch.setattr(rel.rec,"LAYOUT",rel.layout(EMPTY))
    # Exercise protected format and write-once semantics using disposable local files.
    def save(path,data):
        with path.open("xb") as f:
            f.write(data)
    monkeypatch.setattr(rel,"save_record",save)
    monkeypatch.setattr(section1_capture._Protected,"read_bytes",lambda self:self.path.read_bytes())
    local = Binding("test","operational","testGW",str(uuid4()),str(uuid4()),((app.ROOM,"ESP1"),))
    job = object.__new__(app.Run)
    job.work, job.folder = tmp_path,tmp_path/"candidate"
    job.local,job.station,job.gateway,job.retired = local,STATION,GW,(OLD,)
    job.base = {"previous":"old"}
    job.old = SimpleNamespace(local=SimpleNamespace(head=SimpleNamespace(boot=b"A"*16)),
                              wireless=SimpleNamespace(head=SimpleNamespace(boot=b"B"*16)))
    job.saved = {"ESP2":(STATION,EMPTY),"ESP-M":(GW,EMPTY)}
    job.unchanged = lambda: None
    job.devices = {"ESP2":ROM(STATION), "ESP-M":ROM(GW)}
    @contextmanager
    def connect(board,phase,station):
        yield job.devices[board],ADAPTER,station
    job.connect = connect
    monkeypatch.setattr(app,"confirm",lambda p:None)
    monkeypatch.setattr(app,"getpass",lambda p:job.seal)
    monkeypatch.setattr(app,"dashboard",lambda *a:nullcontext((8765,None)))
    return job


def ready(job):
    rel.stage(job.folder,rel.plan_for(job.local,STATION,GW),KEY)
    for name,image in IMAGES.items():
        build = job.folder/("build-"+name)
        build.mkdir()
        (build/(name+".ino.bin")).write_bytes(image)
    manifest = job.manifest({name:rel.sha(image) for name,image in IMAGES.items()})
    rel.protect(job.work/"review.dpapi",manifest)
    job.review()
    assert job.binding.nodes == ((app.ROOM,"ESP2"),)
    assert not job.binding.destination and not job.binding.relay
    assert not (job.folder/"bundle/enrollment.json").exists()
    assert not (job.folder/"MainUnit/FirebaseConfig.h").exists()
    assert KEY not in (job.folder/"Room1/EnrollmentPin.h").read_bytes()


def test_backup_dump_copy_and_integrity(lab):
    rom = lab.devices["ESP2"]
    data = app.dump(rom,ADAPTER,STATION)
    rel.save_backup(lab.work,"ESP2",STATION,data)
    assert rel.backup(lab.work,"ESP2") == (STATION,EMPTY)
    with pytest.raises(FileExistsError):
        rel.save_backup(lab.work,"ESP2",STATION,data)
    with (lab.work/"ESP2.dpapi").open("r+b") as f:
        f.seek(-1,2)
        f.write(b"x")
    with pytest.raises(ValueError):
        rel.backup(lab.work,"ESP2")
    assert not rom.calls


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_current_user_encrypted_synthetic_copy(tmp_path):
    from shutil import copyfile
    other = tmp_path/"second"
    other.mkdir()
    data = b"disposable test pattern"+EMPTY[23:]
    rel.save_backup(tmp_path,"ESP2",STATION,data)
    source=tmp_path/"ESP2.dpapi"
    assert data[:100] not in source.read_bytes()
    copyfile(source,other/source.name)
    assert rel.backup(other,"ESP2") == (STATION,data)


def test_registered_board_cannot_be_esp2(lab):
    lab.prior = "02:00:00:00:00:01"
    for mac in (lab.prior,lab.gateway):
        with pytest.raises(ValueError):
            lab.validate("ESP2",mac,EMPTY)


def test_late_backup_corruption(lab):
    rom = lab.devices["ESP2"]
    rom.read_flash = lambda addr, size: b"x"*size if addr else EMPTY[:size]
    with pytest.raises(ValueError):
        app.dump(rom, ADAPTER, STATION)
    assert not list(lab.work.glob("*.dpapi"))


@pytest.mark.parametrize("bad",["nvs","boot","slot","length","partial"])
def test_refuse_unsafe_layout(lab,bad):
    data = bytearray(EMPTY)
    if bad=="nvs": data[app.NVS]=reserved_partition(104,key=OLD)
    if bad=="boot": data[120]=0
    if bad=="slot": data[app.END]=0xe9
    if bad=="length": data.pop()
    if bad=="partial": data[app.NVS.start+88:app.NVS.start+98]=b"fireguard3"
    with pytest.raises(ValueError):
        rel.eligible("ESP2",bytes(data))


@pytest.mark.parametrize("bad",["key","gateway","cloud","image","binding","pin"])
def test_wrong_release_rejected(lab,bad):
    ready(lab)
    if bad=="key": lab.retired=(KEY,)
    if bad=="gateway": lab.gateway=STATION
    if bad=="binding": lab.local=replace(lab.local,site="other")
    if bad=="pin": (lab.folder/"pin/EnrollmentPin.h").write_text("bad")
    if bad in ("cloud","image"):
        (lab.folder/"build-MainUnit/MainUnit.ino.bin").write_bytes(
            IMAGES["MainUnit"]+(b"firebaseio.com" if bad=="cloud" else b"modified"))
    with pytest.raises(ValueError):
        lab.review()


@pytest.mark.parametrize("bad",["station","adapter","stub","changed","long","erase","control"])
def test_no_program_if_changed(lab,bad):
    rom=lab.devices["ESP2"]
    image=IMAGES["Room1"]
    if bad=="station": rom.station=GW
    if bad=="adapter": app.diag.adapter=lambda:("OTHER",None,None)
    if bad=="stub": rom.IS_STUB=True
    if bad=="changed": rom.data[0x9000]=1
    if bad=="long": image+=EMPTY
    if bad=="erase": rom.get_erase_size=lambda *a:rel.SIZE
    if bad=="control": rom._port.in_waiting=1
    with pytest.raises(ValueError):
        app.program(rom,ADAPTER,STATION,EMPTY,"Room1",image)
    assert not rom.calls


def setup_port(lab,ack):
    rom=lab.devices["ESP2"]
    port=rom._port
    port.read=io.BytesIO(b"FG3 WAIT\r\n").read
    port.sent=0
    def send(data):
        assert data==b"FG3I"+KEY
        port.sent+=1
        rom.data[rel.NVS]=reserved_partition(0,key=KEY)
        port.read=io.BytesIO(ack).read
        return len(data)
    port.write=send
    return port


def test_no_repeat_after_lost_ack(lab):
    ready(lab)
    port=setup_port(lab,b"FG3 HOLD\r\n")
    lab.execute("gateway")
    lab.execute("fixture")
    for phase in ("transfer","transfer","verify","producer","first-local"):
        with pytest.raises((ValueError,FileNotFoundError)):
            lab.execute(phase)
    assert port.sent==1 and lab.marker("transfer","attempt").exists()


def test_interrupted_program_never_retried(lab):
    ready(lab)
    def fail(*args): raise OSError("interrupted")
    lab.devices["ESP-M"].flash_block=fail
    with pytest.raises(OSError):
        lab.execute("gateway")
    with pytest.raises(ValueError):
        lab.execute("gateway")
    assert len(lab.devices["ESP-M"].calls)==1


@pytest.mark.parametrize("floor,key",[(0,OLD),(104,KEY),(1,KEY)])
def test_readback_requires_only_new_zero(lab,floor,key):
    rom=lab.devices["ESP2"]
    rom.data[rel.NVS]=reserved_partition(floor,key=key)
    with pytest.raises(ValueError):
        app.enrolled(rom,EMPTY,KEY)
    with pytest.raises(ValueError):
        read_floor(reserved_partition(0,key=KEY),KEY)


def stream(rt,origin,port,*,key=KEY,generation=1):
    assert not rt.publisher and not rt.delivery
    rt.gateway_link="MainUnit connected"
    source=rt.cfg.binding.source
    yield Input(source,1,silent_room=app.ROOM)
    def packet(body,at):
        return Input(source,at,Event(Kind.DIAGNOSTIC,"FG3"),raw="DATA3,"+(body+mac(key,body)).hex())
    body=DATA.pack(b"FG3D",app.ROOM.encode(),1,25.,56.,350,1800,2000,generation,b"T"*16)
    yield packet(body,2)
    challenge,=rt.requests()
    raw=bytes.fromhex(challenge[5:].decode())
    yield packet(b"FG3P"+raw[4:-16],2.02)


@pytest.mark.parametrize("variant",["ok","stop","old","wrong_generation","disconnect"])
def test_end_to_end(lab,monkeypatch,variant):
    ready(lab)
    port=setup_port(lab,b"FG3 STORED\r\n")
    for phase in app.STEPS[:-1]:
        lab.execute(phase)
    assert port.sent==1 and lab.devices["ESP-M"].calls==[(app.APP,4096)]
    assert lab.devices["ESP2"].calls==[(app.APP,8192),(app.APP,12288)]
    assert lab.devices["ESP2"].data[rel.NVS]==reserved_partition(0,key=KEY)
    def feed(rt,origin,port):
        if variant=="disconnect":
            yield Input(rt.cfg.binding.source,0,Event(Kind.DISCONNECT))
            pytest.fail("reconnect")
        yield from stream(rt,origin,port,key=OLD if variant=="old" else KEY,
                          generation=105 if variant=="wrong_generation" else 1)
        if variant=="stop":
            raise KeyboardInterrupt
    monkeypatch.setattr(app.monitor,"inputs",feed)
    monkeypatch.setattr("builtins.input",lambda:"APPROVE ESP2 "+app.ROOM+" 1 "+lab.binding.acquisition_id)
    if variant in ("ok","stop"):
        lab.execute("first-local")
        assert lab.completed("first-local")["seal"]==lab.seal
    else:
        with pytest.raises(ValueError):
            lab.execute("first-local")
        assert not lab.marker("first-local","done").exists()
    with pytest.raises(ValueError):
        lab.execute("first-local")
