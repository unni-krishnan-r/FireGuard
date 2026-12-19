"""Real monitor, advisory and disposable FULL SQLite stores for every tested arm."""
from collections import Counter
from dataclasses import replace
import math
from pathlib import Path
import tempfile
import time

from support import (KEYS, MODEL, PIN, R, ROOMS, SRC, RestartRuntime, config, finish,
                     item, reply, send, tick, wire)
from detection_engine.runtime import Runtime, Input
from detection_engine.stream import decode


def sample(e,q,temp=None,gas=-1):
    t = 26+(q%5-2)/6 if temp is None else temp
    return wire(e,q,t=float(f"{t:.1f}"),h=53+q%3,g=gas,o=1850+q%19)


def sweep(folder, lost):
    results=Counter()
    for head in range(1,131):
        cfg = config(folder/f"case-{lost}-{head}.sqlite")
        with RestartRuntime(cfg,KEYS) as rt:
            for q in range(1,head+1):
                assert send(rt,sample(1,q),q*2-.02)
            for delta in range(2,21,2):
                tick(rt,2*head+delta)
            assert rt.monitor.rooms[SRC,R].health=="OFFLINE"
            for q in range(1+lost,11):
                s=send(rt,sample(2,q,66),2*head+20+2*q-.02)
                assert s.severity=="CRITICAL"
                if q==lost+1:
                    assert s.transition.action=="open"
                    results["first_delivered_critical"]+=1
                results["confirmed_readings"]+=1
            assert rt.counts["open"]==1 and rt.store.unresolved(R)==0
        if head in (9,10,64,65,66):
            with RestartRuntime(cfg,KEYS) as rt:
                assert rt.gate.heads[R].seq==10 and rt.health()["active"]==1
                results["durable_heads"]+=1
    return dict(results,misses=0,heads=130,first_lost=lost,proof_delay_s=.02)


def partition(folder):
    cfg = config(folder/"no-proof")
    with RestartRuntime(cfg,KEYS) as rt:
        for q in range(1,11):
            rt.process(item(sample(1,q,66),2*q))
            assert rt.requests() and rt.store.unresolved(R)==q
            tick(rt,2*q+1.1)
            assert not rt.health()["active"] and rt.health()["coverage_degraded"]
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.store.unresolved(R)==10
        assert send(rt,sample(2,1,66),24).severity=="CRITICAL"
        for q in range(2,24):
            assert send(rt,sample(2,q,26,310+q%11),24+q*2).severity=="CRITICAL"
        assert rt.health()["active"]==1
    return dict(no_proof_burst_confirmed=0,immediate_advisories=10,recovered=10,
                reconnect_current_critical=1,cleared_with_unresolved=False)


def storms(folder, stuck=False):
    cfg=replace(config(folder/("stuck" if stuck else "storms")),mode="hybrid",model=MODEL,trusted_sha256=PIN)
    ids={}
    opens=closes=escalations=0
    for i in range(64):
        with RestartRuntime(cfg,KEYS) as rt:
            assert rt.advisor.model
            if i==0:
                for q in range(1,29):
                    for r in ROOMS:
                        hot=q>=26
                        s=send(rt,wire(1,q,r,t=47 if hot else 26,g=1150 if hot else 310+q%11),2*q)
                        if q==28:
                            assert s.severity=="WARNING"
                            ids[r]=s.incident_id
            for j in range(4):
                e=2+i*4+j
                for r in ROOMS:
                    s=send(rt,wire(e,1,r,t=66 if e==2 else 26,g=-1),56+2*e)
                    assert s.incident_id==ids[r] and s.severity=="CRITICAL" and not s.baseline_ready
                    assert not s.learned and rt.advisor.streaks[SRC,r]==0
            if i==63:
                for q in range(2,304):
                    for r in ROOMS:
                        values={} if stuck else dict(t=26+(q%5-2)/6,h=53+q%3,o=1850+q%19)
                        s=send(rt,wire(e,q,r,g=-1 if q<300 else 310+q%11,**values),56+2*e+2*(q-1))
                        assert s.incident_id==(ids[r] if stuck or q<303 else None)
                        if stuck and q==303:
                            assert any(reason.endswith("_STUCK") for reason in s.reasons)
            opens+=rt.counts["open"]
            closes+=rt.counts["close"]
            escalations+=rt.counts["escalate"]
            assert not rt.advisor.failures
    assert opens==escalations==len(set(ids.values()))==3 and closes==(0 if stuck else 3)
    return dict(simultaneous_resets=256,receiver_reopens=63,open=opens,close=closes,
                escalations=escalations,closure_q=None if stuck else 303,advice_failures=0)


def quantiles(ns):
    xs=sorted(ns)
    return {str(p):round(xs[math.ceil(len(xs)*p/100)-1]/1e6,5) for p in (50,95,99,100)}


def benchmark(folder):
    cfg=replace(config(folder/"verified"),mode="hybrid",model=MODEL,trusted_sha256=PIN)
    times={"legacy":[],"verified":[],"signal":[]}
    samples=0
    with Runtime(replace(cfg,database=folder/"legacy")) as old,RestartRuntime(cfg,KEYS) as new:
        for q in range(1,5401):
            for r in ROOMS:
                hot=60<=q%450<64
                t=66 if hot else 26+(q%5-2)/6
                g=310+q%11
                packet=wire(1,q,r,t=t,h=53+q%3,g=g,o=1850+q%19)
                at=q*2.
                line=f"DATA,{r},{q},{t:.1f},{53+q%3}.0,{g},{1850+q%19}\n".encode()
                start=time.perf_counter_ns()
                event,=decode(SRC,[line])
                legacy=old.process(Input(SRC,at,event))
                times["legacy"].append(time.perf_counter_ns()-start)
                start=time.perf_counter_ns()
                assert new.process(item(packet,at-.02)) is None
                signal=time.perf_counter_ns()-start
                if hot:
                    times["signal"].append(signal)
                proof=reply(new.requests()[0],packet)
                start=time.perf_counter_ns()
                current=new.process(item(proof,at))
                times["verified"].append(signal+time.perf_counter_ns()-start)
                assert current==legacy,(r,q)
                samples+=1
        assert old.counts["open"]==new.counts["open"]==36
        queues={path.name:path.stat().st_size for path in folder.glob("*") if
                path.name.startswith(("legacy","verified"))}
        assert new.store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert new.store.unresolved(R)==0
        count=new.health()["outstanding"]
    started=time.perf_counter()
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.health()["outstanding"]==count
    return dict(paired=samples,identical_snapshots_and_advice=samples,simulated_hours=3,
                opens=36,backlog=count,latency_ms={k:quantiles(v) for k,v in times.items()},
                sampled_storage_bytes=queues,reopen_s=round(time.perf_counter()-started,4))


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-scenarios-") as tmp:
        folder=Path(tmp)
        results=dict(original=sweep(folder,0),first_loss=sweep(folder,1),partition=partition(folder),
                     storms=storms(folder),stuck=storms(folder,True))
        print(results,flush=True)
        results["profile"]=benchmark(folder)
        finish("scenarios",results)
