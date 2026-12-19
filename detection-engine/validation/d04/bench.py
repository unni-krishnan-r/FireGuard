"""Three-hour event-time benchmark. No cloud calls and no active SDK workers."""
from collections import Counter
from dataclasses import replace
import logging
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time

from common import MODEL, PIN, ROOMS, finish, peak, start, summary
from detection_engine.binding import Binding
from detection_engine.delivery import Ack
from detection_engine.runtime import Config, Runtime, Input
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode

BIND = Binding("lab","synthetic","v04","00000000-0000-4000-8000-000000000001",
               "00000000-0000-4000-8000-000000000002",
               tuple((r,f"node{k}") for k,r in enumerate(ROOMS)))
SRC = BIND.source
SET = Settings(capacity=3,polarity=Polarity.FALLING)
TICKS = 5400


def config(path=None,mode="hybrid",limit=256):
    return Config(mode=mode,model=MODEL,trusted_sha256=PIN,settings=SET,telemetry_every=1,
                  database=path,continuity=bool(path),binding=BIND if path else None,outbox_limit=limit)


def item(room,seq,at,temp=None,gas=None):
    t = 26+(seq%5-2)/6 if temp is None else temp
    g = 312+seq%11 if gas is None else gas
    data = f"DATA,{room},{seq},{t:.1f},{53+seq%3:.1f},{g},{1850+seq%19}\n"
    event, = decode(SRC,(data.encode("ascii"),))
    return Input(SRC,at,event)


def stream(drop):
    for tick in range(TICKS):
        for index,room in enumerate(ROOMS):
            # 8 seconds of loss every 120 seconds. One incident per room per 15 min.
            if drop and 30 <= tick%60 < 34:
                yield Input(SRC,2*tick,silent_room=room)
                continue
            hot = 80+index*10 <= tick%450 < 88+index*10
            yield item(room,tick+1,2*tick,64 if hot else None)


def size(path):
    return sum(p.stat().st_size for p in path.parent.glob(path.name+"*"))


class Sink:
    def __init__(self):
        self.ids = set()
        self.counts = Counter()

    def send(self,envelope):
        key = envelope["idempotency_key"]
        assert key not in self.ids
        self.ids.add(key)
        self.counts[envelope["kind"]] += 1
        return Ack(key,True)


def measure(path,mode,drop):
    cfg = config(path,mode)
    samples, ticks, series = [], [], []
    with Runtime(cfg) as runtime:
        assert (runtime.advisor.model is not None) == (mode=="hybrid")
        start_cpu, t0 = time.process_time(), time.perf_counter()
        for i,x in enumerate(stream(drop),1):
            t = time.perf_counter_ns()
            runtime.process(x)
            (samples if x.event else ticks).append((time.perf_counter_ns()-t)/1e6)
            if path and i%2700 == 0:
                series.append(dict(sim_min=i//90,bytes=size(path),**runtime.store.counts()))
        wall, cpu = time.perf_counter()-t0,time.process_time()-start_cpu
        result = dict(wall_s=round(wall,4),cpu_s=round(cpu,4),cpu_pct_one_core=round(100*cpu/wall,2),
                      process_peak_mib=peak(),calls_per_s=round(i/wall,2),
                      process_ms=summary(samples),heartbeat_ms=summary(ticks),counters=runtime.counts)
        assert runtime.counts["processed"]==len(samples)
        assert runtime.counts["open"]==runtime.counts["close"]==36
        if path:
            result["growth"]=series
            result["before_close_bytes"]=size(path)
    if path:
        result["closed_bytes"]=size(path)
        count=runtime.counts["envelopes"]
        sink=Sink()
        t=time.perf_counter()
        with Runtime(cfg) as recovered:
            opened=time.perf_counter()
            assert sum(recovered.store.counts().values())==count
            assert recovered.store.db.execute("PRAGMA quick_check").fetchone()==("ok",)
            t1=time.perf_counter()
            while recovered.store.deliver(sink,budget=1024):
                pass
            elapsed=time.perf_counter()-t1
            assert len(sink.ids)==count and sum(recovered.store.counts().values())==0
            result.update(reopen_s=round(opened-t,4),drain_s=round(elapsed,4),
                          mock_acks_per_s=round(count/elapsed,2),receipts=sink.counts)
        result["drained_closed_bytes"]=size(path)
        status=TICKS*2//15
        # Same-document listener overlap possible. Document touches, not a billing claim.
        result["projection"]=dict(events=count,marker=1,status=status,writes=count+status+1,
            local_headroom=18000-count-status-1,viewer_updates=count+status+1,
            with_extra_incident_listener=count+status+1+sink.counts["incident"],
            adapter_marker_gets_if_all_successful=status+1,
            drain_floor_at_3_per_s=round((count-1)/3,1))
    return result


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    logging.disable(logging.WARNING)
    env=start()
    data={}
    with tempfile.TemporaryDirectory(prefix="fg-d04-perf-") as tmp:
        assert shutil.disk_usage(tmp).free > 2**30
        for label,mode,durable,drop in [("rule","rule",False,False),
            ("hybrid","hybrid",False,False),("bound","hybrid",True,False),
            ("loss","hybrid",True,True)]:
            data[label]=measure(Path(tmp)/(label+".sqlite") if durable else None,mode,drop)
            print(label,data[label]["calls_per_s"],flush=True)
    finish(env,"performance.json",dict(sqlite=sqlite3.sqlite_version,ticks=TICKS,profiles=data))
