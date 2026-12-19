"""Isolated experiment. Never use this codec, store or gate for operational input."""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import time
from unittest.mock import patch

import psutil

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1]
ROOT = ENGINE.parent
sys.path.insert(0, str(ENGINE / "src"))
from detection_engine import outbox_v2
from detection_engine.advisory import load
from detection_engine.binding import Binding
from detection_engine.continuity import History, Tracker
from detection_engine.contract import MOD, ROOM, Kind
from detection_engine.delivery import encode, fingerprint
from detection_engine.runtime import Runtime, Config, Input
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode

BASE = "ad3e38d1271edcb1948c21ce05b73db69f27c48d"
MODEL = ENGINE / "generated/lab/fit/forest.model.json"
PIN = "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"
ROOMS = tuple(f"B41-F1-R{i}" for i in range(1,4))
R = ROOMS[0]
BIND = Binding("lab","synthetic","v04","00000000-0000-4000-8000-000000000001",
               "00000000-0000-4000-8000-000000000002",
               tuple((r,f"node{k}") for k,r in enumerate(ROOMS)))
SRC = BIND.source
CFG = Settings(capacity=3,polarity=Polarity.FALLING)
MAX_E = (1 << 64)-1
# Explicit little-endian test layout; no native alignment or native struct casts.
WIRE = struct.Struct("<2sBB16sQIIffii")
assert WIRE.size == 52


def verify():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert subprocess.check_output(["git","rev-parse","HEAD"], cwd=ROOT,text=True).strip()==BASE
    subprocess.run(["git","diff","--quiet","HEAD","--"],cwd=ROOT,check=True)
    hashes=(HERE/"baseline.sha256").read_text(encoding="utf8").splitlines()
    assert len(hashes)==22
    for row in hashes:
        h,name=row.split("  ",1)
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,name
    return len(hashes)


def start():
    return dict(commit=BASE,original_files_checked=verify(),python=platform.python_version(),
                platform=platform.platform(),logical_cpus=os.cpu_count(),synthetic=True,
                t=time.perf_counter(),cpu=time.process_time())


def finish(env,name,data):
    env["elapsed_s"]=round(time.perf_counter()-env.pop("t"),4)
    env["parent_cpu_s"]=round(time.process_time()-env.pop("cpu"),4)
    p=psutil.Process().memory_info()
    env["parent_peak_mib"]=round(getattr(p,"peak_wset",p.rss)/2**20,2)
    verify()
    dest=Path(sys.argv[1])/name
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open("x",encoding="utf8") as f:
        json.dump(dict(environment=env,**data),f,sort_keys=True,indent=2,allow_nan=False)
        f.write("\n")
    print(name,env,flush=True)


def wire(room,generation,seq,temp=26,humidity=53,gas=-1,optical=1850,ms=None):
    if not ROOM.fullmatch(room) or len(room)>15:
        raise ValueError("room")
    return WIRE.pack(b"FG",2,0,room.encode("ascii"),generation,seq,
                     2000*seq%MOD if ms is None else ms,temp,humidity,gas,optical)


def gateway(data,registered):
    """Sender-to-room registration is supplied by the test, not learned from data."""
    if len(data)!=WIRE.size:
        raise ValueError("length")
    magic,version,flags,raw,e,q,ms,t,h,g,o=WIRE.unpack(data)
    if (magic,version,flags)!=(b"FG",2,0) or registered not in ROOMS:
        raise ValueError("header")
    if raw!=registered.encode("ascii").ljust(16,b"\0") or not e or not q:
        raise ValueError("binding or counter")
    line=f"DATA2,{registered},{e},{q},{ms},{t:.1f},{h:.1f},{g},{o}\n".encode("ascii")
    if len(line)>256:
        raise ValueError("length")
    return line


def parse(raw,at):
    if len(raw)>256 or not raw.endswith(b"\n") or b"\n" in raw[:-1] or b"\r" in raw:
        raise ValueError("framing")
    tag,room,e,q,ms,t,h,g,o=raw[:-1].decode("ascii").split(",")
    if tag!="DATA2" or room not in ROOMS:
        raise ValueError("unexpected input")
    for s,low,high in ((e,1,MAX_E),(q,1,MOD-1),(ms,0,MOD-1)):
        if not re.fullmatch("0|[1-9][0-9]{0,19}",s) or not low<=int(s)<=high:
            raise ValueError("counter")
    event,=decode(SRC,[f"DATA,{room},{q},{t},{h},{g},{o}\n".encode("ascii")])
    if event.reading is None:
        raise ValueError("measurement grammar")
    return int(e),Input(SRC,at,event)


def sample(seq,at,room=R,t=None,g=-1,h=None,o=None):
    """Identical measurement formula to d04/bench.item when g=-1."""
    t=26+(seq%5-2)/6 if t is None else t
    h=53+seq%3 if h is None else h
    o=1850+seq%19 if o is None else o
    raw=f"DATA,{room},{seq},{t:.1f},{h:.1f},{g},{o}\n".encode("ascii")
    ev,=decode(SRC,[raw])
    return Input(SRC,at,ev)


def decision(head,e,q,policy="ordered",grant=None):
    """Ordered generation or an explicit, independently confirmed current lease."""
    if type(e) is not int or type(q) is not int or not 1<=e<=MAX_E or not 1<=q<MOD:
        return "format"
    if policy=="lease" and grant!=e:
        return "unconfirmed"
    if head is None:
        return "first"
    if e!=head[0]:
        return "reset" if e>head[0] else "retired"
    return "forward" if q>head[1] else "duplicate" if q==head[1] else "late"


class Lease:
    """Idealized trusted admission plane. Ordinals are test data, not secrets or proof."""
    def __init__(self,watermark=0):
        self.issued=watermark
        self.active=None
        self.pending=None

    def challenge(self):
        if self.issued>=MAX_E:
            raise OverflowError("exhausted")
        self.issued+=1
        self.pending=self.issued
        self.active=None
        return self.pending

    def confirm(self,ordinal,verified):
        if not verified or ordinal!=self.pending or self.pending is None:
            return False
        self.active,self.pending=ordinal,None
        return True


class Sequence(Tracker):
    """The gate checks identity first. A generation never wraps in this protocol."""
    reset=False

    def observe(self,source,room,seq):
        key=source,room
        previous=self.histories.get(key)
        self.histories[key]=History(seq,{seq})
        if self.reset:
            return "possible_restart",0  # reuse the engine's reference/window reset
        if previous is None:
            return "first",0
        assert seq>previous.head
        gap=seq-previous.head-1
        return ("gap" if gap else "next"),gap


class ExperimentalStore(outbox_v2.ContinuityStore):
    """Private schema discriminator. Stock runtime must refuse this file."""
    version=904
    staged=None
    failpoint=None

    def _initialize(self):
        super()._initialize()
        self.db.execute("CREATE TABLE identity_lab(room TEXT PRIMARY KEY, stamp TEXT, checksum TEXT)")

    def _stage(self,messages):
        counts=super()._stage(messages)
        if self.staged:
            room,e,q=self.staged
            stamp=encode([room,str(e),q])
            self.db.execute("INSERT OR REPLACE INTO identity_lab VALUES(?,?,?)",
                            (room,stamp,fingerprint(stamp)))
            if self.failpoint=="inside":
                assert self.db.in_transaction
                os._exit(81)
        return counts

    def restore_heads(self,monitor):
        heads={}
        for room,stamp,digest in self.db.execute("SELECT * FROM identity_lab"):
            if fingerprint(stamp)!=digest:
                raise ValueError("identity checksum")
            label,e,q=json.loads(stamp)
            if (room!=label or room not in ROOMS or str(int(e))!=e or
                    decision(None,int(e),q)!="first"):
                raise ValueError("identity invalid")
            head=monitor.tracker.histories.get((SRC,room))
            if head and head.head>q:
                raise ValueError("tracker ahead of received cursor")
            heads[room]=(int(e),q)
        if set(heads)!={room for (_,room),s in monitor.rooms.items() if s.last is not None}:
            raise ValueError("identity missing or extra")
        return heads


class Lab:
    """Single-owner lab runtime. No SDK worker or device. SQLite only for ordered trials."""
    def __init__(self,policy="ordered",path=None,hybrid=False,binding=BIND):
        if policy not in ("legacy","ordered","lease") or (path and policy!="ordered"):
            raise ValueError("unsupported trial")
        self.policy=policy
        self.heads={}
        self.leases={r:Lease() for r in ROOMS}
        self.last_result=None
        cfg=Config(settings=CFG,mode="hybrid" if hybrid else "rule",model=MODEL,
                   trusted_sha256=PIN,database=path,continuity=bool(path),
                   binding=binding if path else None,outbox_limit=4,telemetry_every=1)
        # Only the current Python process, only during construction of this test instance.
        with patch.object(outbox_v2,"ContinuityStore",ExperimentalStore):
            self.rt=Runtime(cfg)
        try:
            if self.rt.store:
                self.heads=self.rt.store.restore_heads(self.rt.monitor)
            if policy!="legacy":
                previous=self.rt.monitor.tracker
                self.rt.monitor.tracker=Sequence(capacity=3)
                self.rt.monitor.tracker.histories=previous.histories
            if hybrid:
                assert self.rt.advisor.model is not None
        except BaseException:
            if self.rt.store:
                self.rt.store.close()
            raise

    def __enter__(self):
        self.rt.__enter__()
        return self

    def __exit__(self,*args):
        return self.rt.__exit__(*args)

    def grant(self,room):
        lease=self.leases[room]
        e=lease.challenge()
        assert lease.confirm(e,True)
        return e

    def tick(self,room,at):
        return self.rt.process(Input(SRC,at,silent_room=room))

    def send(self,e,x):
        if self.policy=="legacy":
            return self.rt.process(x)
        r=x.event.reading
        if x.source!=SRC or r is None or r.source!=SRC or r.room not in ROOMS:
            self.last_result="binding"
            return None
        key=SRC,r.room
        state=self.rt.monitor.rooms.get(key)
        if (not math.isfinite(x.at) or x.at<0 or state and
            (x.at<state.clock or state.last is not None and x.at<=state.last)):
            self.last_result="clock"
            return None
        head=self.heads.get(r.room)
        result=decision(head,e,r.seq,self.policy,self.leases[r.room].active)
        self.last_result=result
        if result not in ("first","reset","forward"):
            return None
        tracker=self.rt.monitor.tracker
        tracker.reset=result=="reset"
        if tracker.reset:
            tracker.histories.pop(key,None)
            state.break_run()
            state.baseline.reset()
            self.rt.advisor.streaks.pop(key,None)
        # Separate transport watermark even when a record has invalid siblings.
        if x.event.kind==Kind.INVALID:
            prior=tracker.histories.get(key)
            if prior and r.seq-prior.head>=MOD//2:
                tracker.histories.pop(key)
        if self.rt.store:
            self.rt.store.staged=(r.room,e,r.seq)
        try:
            pair=self.rt.process(x)
            assert pair is not None
            self.heads[r.room]=(e,r.seq)
            return pair
        finally:
            if self.rt.store:
                self.rt.store.staged=None
            tracker.reset=False
