"""FG3 receiver regression vectors. Synthetic, public, deterministic test material only."""
from dataclasses import replace
import hashlib
import hmac
import json
import struct

import pytest

from detection_engine import gateway
from detection_engine.binding import Binding
from detection_engine.contract import Event, Kind
from detection_engine.restart import RestartRuntime
from detection_engine.runtime import Config, Runtime, Input
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode

ROOMS = tuple(f"B41-F1-R{i}" for i in range(1,4))
R = ROOMS[0]
KEYS = {r: bytes([i+1])*32 for i,r in enumerate(ROOMS)}
BIND = Binding("lab","synthetic","demo","00000000-0000-4000-8000-000000000001",
               "00000000-0000-4000-8000-000000000002",
               tuple((r,f"node{k}") for k,r in enumerate(ROOMS)))
SRC = BIND.source
MAX = (1<<64)-1


def config(path):
    return Config(settings=Settings(capacity=3,polarity=Polarity.FALLING),
                  database=path,continuity=True,binding=BIND,outbox_limit=12,telemetry_every=1)


def tag(room, body):
    return hmac.new(KEYS[room],body,hashlib.sha256).digest()[:16]


def wire(e, q, room=R, t=26., h=53., g=310, o=1850, boot=None, ms=None):
    # Independent offset-by-offset serialization of the embedded ABI.
    raw = bytearray(68)
    raw[:4] = b"FG3D" if e else b"FG3U"
    raw[4:4+len(room)] = room.encode()
    struct.pack_into("<IffiiI",raw,20,q,t,h,g,o,ms if ms is not None else 2000*q % 2**32)
    raw[44:52] = e.to_bytes(8,"little")
    raw[52:68] = (boot if boot is not None else e+1).to_bytes(16,"little")
    return bytes(raw) + tag(room,raw)


def reply(ask, latest):
    assert ask.startswith(b"ASK3,") and ask.endswith(b"\n")
    q = bytes.fromhex(ask[5:].decode())
    room = latest[4:20].rstrip(b"\0").decode()
    assert len(q)==68 and q[:4]==b"FG3Q" and q[4:20]==latest[4:20]
    assert tag(room,q[:-16])==q[-16:] and q[20:36]==latest[-16:]
    assert latest[:4]==b"FG3D" and tag(room,latest[:-16])==latest[-16:]
    body = b"FG3P"+q[4:-16]
    return body+tag(room,body)


def item(raw, at):
    return Input(SRC,at,Event(Kind.DIAGNOSTIC,"FG3"),raw="DATA3,"+raw.hex())


def send(rt, raw, at):
    assert rt.process(item(raw,at)) is None
    ask, = rt.requests()
    return rt.process(item(reply(ask,raw),at+.02))[0]


def tick(rt, at, room=R):
    return rt.process(Input(SRC,at,silent_room=room))


def test_first_lost_restart_and_duplicate(tmp_path):
    with RestartRuntime(config(tmp_path/"s"),KEYS) as rt:
        send(rt,wire(1,65),2)
        tick(rt,22)
        hot = wire(2,2,t=66,g=-1)
        opened = send(rt,hot,26)
        assert opened.severity=="CRITICAL" and opened.transition.action=="open"
        assert "VERIFIED_RESTART" in opened.reasons
        for data in (hot,wire(1,66,t=66),wire(2,1,t=66)):
            assert rt.process(item(data,27)) is None and not rt.requests()
        assert rt.counts["fg3_duplicate"]==rt.counts["fg3_retired"]==rt.counts["fg3_historical"]==1
        assert rt.health()["active"]==1 and rt.store.unresolved(R)==0


@pytest.mark.parametrize("fault",["expiry","disconnect","reopen","wrong_nonce","newer","bad_mac"])
def test_unresolved_critical_survives(tmp_path,fault):
    cfg = config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        hot = wire(2,1,t=66)
        rt.process(item(hot,1))
        proof = reply(rt.requests()[0],hot)
        assert rt.health()["coverage_degraded"] and rt.store.unresolved(R)==1
        assert rt.health()["active"]==0
        if fault=="disconnect":
            rt.process(Input(SRC,1.1,Event(Kind.DISCONNECT)))
        elif fault=="newer":
            rt.process(item(wire(3,1),1.1))
        elif fault=="wrong_nonce":
            body = proof[:36] + bytes(v^1 for v in proof[36:52])
            proof = body+tag(R,body)
        elif fault=="bad_mac":
            proof = proof[:-1]+bytes([proof[-1]^1])
        if fault!="reopen":
            assert rt.process(item(proof,2.01 if fault=="expiry" else 1.2)) is None
        assert rt.health()["active"]==0
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.process(item(proof,1.3)) is None and rt.store.unresolved(R)==1
        assert not rt.gate.heads and rt.health()["active"]==0
        assert send(rt,hot,3).severity=="CRITICAL" and not rt.store.unresolved(R)


def test_three_rooms_active_hold(tmp_path):
    cfg = config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        ids = [send(rt,wire(1,1,r,t=66),2).incident_id for r in ROOMS]
        assert len(set(ids))==3
        rt.process(item(wire(2,1,t=66),4))
        tick(rt,6)
        for r in ROOMS:
            for q in range(2,9):
                s = send(rt,wire(2,q,r,g=310+q),6+2*q)
            assert s.incident_id==(ids[0] if r==R else None)
        assert rt.health()["active"]==1 and s.health!="DEGRADED"
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.monitor.rooms[SRC,R].incident==ids[0] and rt.store.unresolved(R)==1


def test_invalid_rollover_and_binding(tmp_path):
    cfg = config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        assert send(rt,wire(MAX-1,2**32-1,ms=2**32-1),1)
        assert send(rt,wire(MAX,1,ms=1,h=101,t=66),2).severity=="CRITICAL"
        for raw in (wire(MAX,0),wire(0,3,t=66),wire(MAX,2,boot=10,t=66),wire(MAX,1,t=26)):
            assert rt.process(item(raw,3)) is None and not rt.requests()
        assert rt.counts["fg3_conflict"]==2
        assert rt.store.unresolved(R)==2
        assert rt.health()["coverage_degraded"]
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.gate.heads[R].generation==MAX and rt.gate.heads[R].seq==1
        assert send(rt,wire(MAX,2,t=float("nan"),h=float("nan"),g=-1,o=-1),5).health=="DEGRADED"
    with pytest.raises(ValueError):
        RestartRuntime(cfg,{**KEYS,R:b"x"*32})
    with pytest.raises(ValueError):
        RestartRuntime(replace(cfg,binding=replace(BIND,site="wrong")),KEYS)
    with pytest.raises(ValueError):
        Runtime(cfg)


@pytest.mark.parametrize("sql",["DELETE FROM verified","DELETE FROM evidence","UPDATE verified SET checksum='bad'",
                                 "UPDATE evidence SET unresolved=0","UPDATE verified SET frame=NULL"])
def test_corruption_denied(tmp_path,sql):
    cfg = config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        send(rt,wire(1,1),1)
        rt.process(item(wire(2,1,t=66),3))
        with rt.store.db:
            rt.store.db.execute(sql)
    with pytest.raises(ValueError):
        RestartRuntime(cfg,KEYS)


def test_legacy_is_advisory_only_and_no_export(tmp_path):
    cfg = config(tmp_path/"s")
    with Runtime(cfg) as old:
        assert old.store.version==2
    with pytest.raises(ValueError):
        RestartRuntime(cfg,KEYS)
    cfg = replace(cfg,database=tmp_path/"fresh")
    with RestartRuntime(cfg,KEYS) as rt:
        line = f"DATA,{R},1,66.0,51.0,-1,1850"
        ev, = decode(SRC,[(line+"\n").encode()])
        assert rt.process(Input(SRC,1,ev,raw=line)) is None
        assert rt.store.unresolved(R)==1 and rt.health()["active"]==0
        with pytest.raises(ValueError):
            rt.start_delivery(None)
        with pytest.raises(ValueError):
            rt.start_status()


def test_corrupt_critical_is_visible_and_cannot_train(tmp_path):
    cfg = config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        data = bytearray(wire(9,1,t=66))
        data[-1] ^= 1
        for at in (1,2):
            assert rt.process(item(data,at)) is None and not rt.requests()
        assert not rt.gate.heads and not rt.monitor.rooms
        assert rt.store.unresolved(R)==1
        assert rt.store.db.execute("SELECT cause,occurrences FROM evidence").fetchone()==("untrusted",2)
        assert send(rt,wire(2,1),4).health=="DEGRADED"
        assert not rt.monitor.rooms[SRC,R].baseline.samples


def test_new_boot_supersedes_old_response(tmp_path):
    with RestartRuntime(config(tmp_path/"s"),KEYS) as rt:
        first,second = wire(7,11,t=66), wire(8,3)
        rt.process(item(first,2))
        old = reply(rt.requests()[0],first)
        rt.process(item(second,2.2))
        new = reply(rt.requests()[0],second)
        assert rt.process(item(old,2.3)) is None
        assert rt.process(item(new,2.4))[0].severity=="UNKNOWN"
        assert rt.gate.heads[R].generation==8 and rt.store.unresolved(R)==1
        assert not rt.health()["active"]


def test_live_command_with_duplex_mock(tmp_path):
    packet = wire(8,2,t=66)
    class Device(gateway.MockSerial):
        def __call__(self,**kwargs):
            self.is_open=True
            self.buffer=b"DATA3,"+packet.hex().encode()+b"\n"
            return self

        @property
        def in_waiting(self):
            return len(self.buffer)

        def read(self,n):
            self.at += .04 if self.buffer else .5
            out,self.buffer=self.buffer[:n],self.buffer[n:]
            return out

        def write(self,raw):
            self.buffer=b"DATA3,"+reply(raw,packet).hex().encode()+b"\n"
            return len(raw)

    binding = tmp_path/"registration"
    binding.write_text(json.dumps(BIND.public()))
    keys = tmp_path/"keys"
    keys.write_text(json.dumps(dict(acquisition_id=BIND.acquisition_id,
                                 nodes={n:KEYS[r].hex() for r,n in BIND.nodes})))
    args = gateway.arguments(["live","--port","MOCK","--source","demo","--db",str(tmp_path/"s"),
           "--continuity","--binding",str(binding),"--restart-keys",str(keys),"--duration","1",
           *[x for r in ROOMS for x in ("--room",r)]])
    result = gateway.capture(args,mock=Device())
    assert result["active"]==1 and result["freshness"][R]["state"]=="verified"
