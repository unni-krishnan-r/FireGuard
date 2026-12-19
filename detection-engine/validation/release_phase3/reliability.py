"""Durable sparse horizon experiment and real worker with a virtual owner clock."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
from unittest.mock import patch
from common import BIND, KEYS, R, ROOMS, SRC, RestartRuntime, config, finish, item, send, tick, wire
from detection_engine import background
from detection_engine.delivery import Ack
from detection_engine.runtime import Runtime, Input
from detection_engine.proof import decode_frame
from detection_engine.settings import Polarity


def hazards(path):
    result={}
    for label in ("steady","receiver_restart","device_restart","unknown","missing","invalid"):
        cfg=config(path/label)
        if label=="unknown":
            cfg=replace(cfg,settings=replace(cfg.settings,polarity=Polarity.UNKNOWN))
        with RestartRuntime(cfg,KEYS) as rt:
            for i in range(1,31):
                send(rt,wire(1,i,t=26+(i%5-2)/6,g=312+i%11,h=53+i%3,o=1850+i%19),2*i)
            ready=rt.monitor.rooms[SRC,R].baseline.ready
            if label not in ("steady","device_restart"):
                if label=="receiver_restart":
                    continue
                inc=send(rt,wire(1,31,t=66),62).incident_id
                for i in range(1,101):
                    bad=label=="invalid"
                    snap=send(rt,wire(2,i,h=101 if bad else 53+i%3,
                              g=-1 if label=="missing" else 312+i%11,o=1850+i%19),62+2*i)
                    assert snap.incident_id==inc
                result[label]=dict(held_for=100,health=snap.health,peak=str(snap.severity))
            else:
                for i in range(31,36):
                    cold=label=="device_restart"
                    snap=send(rt,wire(2 if cold else 1,i-30 if cold else i,t=33,g=570,h=53+i%3,o=1850+i%19),2*i)
                result[label]=dict(learned_before=ready,after_five=snap.severity)
    with RestartRuntime(config(path/"receiver_restart"),KEYS) as rt:
        cold=rt.monitor.rooms[SRC,R].baseline.ready
        for i in range(31,36):
            snap=send(rt,wire(1,i,t=33,g=570,h=53+i%3,o=1850+i%19),2*i)
        result["receiver_restart"]=dict(ready_on_reopen=cold,after_five=snap.severity)
    return result


def sparse(path):
    cfg=config(path/"holds")
    result={}
    ids={}
    for day in range(7):
        with RestartRuntime(cfg,KEYS) as rt:
            for h in range(24*day,24*day+24):
                for r in ROOMS:
                    at=3600*h+1
                    snap=send(rt,wire(h+1,1,r,t=66),at)
                    ids.setdefault(r,snap.incident_id)
                    assert snap.incident_id==ids[r]
                    rt.process(item(wire(h+1,2,r,t=66),at+2))
                    rt.requests()
                    tick(rt,at+4,r)
                    for i in range(3,10):
                        s=send(rt,wire(h+1,i,r,g=310+i),at+2*i)
                        assert s.incident_id==ids[r]
                    tick(rt,at+50,r)
                    assert rt.monitor.rooms[SRC,r].incident==ids[r]
        with RestartRuntime(cfg,KEYS) as rt:
            assert sum(rt.store.unresolved(r) for r in ROOMS)==(day+1)*72
            assert rt.health()["active"]==3
            if day in (0,2,6):
                result[24*(day+1)]=dict(unresolved=(day+1)*72,active=3,
                    db_bytes=cfg.database.stat().st_size,**rt.store.counts())
    return result


def poller(path,period):
    class Delivery:
        binding=BIND
        status="ok"
        def send(self,envelope):
            return Ack(envelope["idempotency_key"],True)
    now=SimpleNamespace(t=0.)
    clock=SimpleNamespace(monotonic=lambda:now.t,time=time.time)
    cfg=replace(config(path/("poll"+str(period))),outbox_limit=500)
    with Runtime(cfg) as rt,patch.object(background,"time",clock):
        for i in range(1,141):
            e=decode_frame("DATA3,"+wire(1,i,g=310+i%5).hex(),SRC,KEYS).event
            rt.process(Input(SRC,i*2,e))
        initial=rt.health()["outstanding"]
        worker=rt.start_delivery(Delivery,budget=120,rate=3)
        for ms in range(0,30000,period):
            now.t=ms/1000
            worker.poll()
            deadline=time.monotonic()+4
            while worker.pending and worker.results.empty():
                assert time.monotonic()<deadline
                time.sleep(.0002)
        worker.close()
        completed=initial-rt.health()["outstanding"]
        assert 0<completed<=90
        return dict(completed=completed,per_second=round(completed/30,3),initial=initial)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-sparse-") as tmp:
        p=Path(tmp)
        finish("reliability",dict(controls=hazards(p),sparse=sparse(p),
            poll_interval_ms={n:poller(p,n) for n in (2000,1000,250,50,10)}))
