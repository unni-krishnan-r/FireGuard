"""Durable FG3 reference controls and adverse cases. Each case owns an isolated SQLite file."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import random
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"restart_phase2"))
from support import KEYS, R, ROOMS, SRC, RestartRuntime, config, finish, item, send, tick, wire
from detection_engine import references
from detection_engine.delivery import encode
from detection_engine.settings import Polarity, Sensor

SEEDS=(412090,412091)
COMPATIBLE=("receiver","node","both","offline","active","pending","full","invalid_sibling","repeated","edge")
ADVERSE=("elapsed","wall","rollback","tamper","earlier_head","format","partial","deleted")
TRIALS=50


def control(path,mode):
    # Same samples and arrival times as Phase 3 reliability.py, including the +20 ms proof.
    cfg=config(path/mode)
    def suffix(rt):
        reboot=mode in ("device_restart","both")
        trace=[]
        for i in range(31,36):
            snap=send(rt,wire(2 if reboot else 1,i-30 if reboot else i,t=33,g=570,
                              h=53+i%3,o=1850+i%19),2*i)
            trace.append(str(snap.severity))
            assert not snap.learned and snap.baseline_ready
        assert trace[-1]=="WARNING"
        return trace
    with RestartRuntime(cfg,KEYS) as rt:
        for i in range(1,31):
            send(rt,wire(1,i,t=26+(i%5-2)/6,g=312+i%11,h=53+i%3,o=1850+i%19),2*i)
        assert rt.monitor.rooms[SRC,R].baseline.ready
        if mode in ("device_restart","steady"):
            return suffix(rt)
    with RestartRuntime(cfg,KEYS) as rt:
        return suffix(rt)


def oracle(values,settings):
    expected=[]
    for col,floor in zip(zip(*values),settings.noise_floor,strict=True):
        c=median(col)
        scale=max(floor,1.4826*median(abs(x-c) for x in col))
        expected.append((c,scale))
    return expected


def references_of(rt,r):
    model=rt.monitor.rooms[SRC,r].baseline
    return [(model.reference[s].center,model.reference[s].scale) for s in Sensor]


def trial(folder,seed,index,mode,c,timings,starts,footprints,identities):
    rng=random.Random(seed*100000+index)
    room=ROOMS[index%3]
    polarity=(Polarity.RISING,Polarity.FALLING)[index%2]
    cfg=config(folder/"test.sqlite")
    cfg=replace(cfg,settings=replace(cfg.settings,polarity=polarity),telemetry_every=0)
    trained=rng.randint(22,42)
    if mode=="full":
        trained=rng.randint(65,74)
    if mode=="partial":
        trained=rng.randint(3,14)
    epoch=rng.randint(2,2**48)
    clock=[1800000000000+100000*index]
    stream=[]
    with patch.object(references,"_wall_ms",lambda:clock[0]):
        def opened():
            before=time.perf_counter_ns()
            owner=RestartRuntime(cfg,KEYS)
            if owner.store.session>1:
                starts.append(time.perf_counter_ns()-before)
            return owner
        rt=opened()
        q=0
        at=0
        def observe(values):
            nonlocal q,at
            q+=1
            at+=2
            clock[0]+=2000
            packet=wire(epoch,q,room,*values)
            started=time.perf_counter_ns()
            snap=send(rt,packet,at-.02)
            timings.append(time.perf_counter_ns()-started)
            return snap
        try:
            for k in range(trained):
                x=(round(26+rng.randint(-2,2)*.1,1),52+k%3,
                   310+(k%3)*4+rng.randrange(4),1840+k%13)
                snap=observe(x)
                if snap.learned:
                    stream.append(tuple(float(v) for v in x))
            key=sha256(encode([room,epoch,stream]).encode()).digest()
            assert key not in identities
            identities.add(key)
            assert snap.baseline_ready==(mode!="partial")
            before=oracle(stream[-cfg.settings.baseline_count:],cfg.settings)
            if mode!="partial":
                assert references_of(rt,room)==before
            old=rt.store.db.execute("SELECT body,seal FROM learned_refs WHERE room=?",(room,)).fetchone()
            footprints.append(len(old[0]))
            inc=None
            if mode=="active":
                inc=observe((66,54,312,1840)).incident_id
                assert inc
            elif mode=="pending":
                rt.process(item(wire(epoch,q+1,room,t=66),at+1))
                rt.requests()
                tick(rt,at+3,room)
                q+=1
                at+=4
            elif mode=="offline":
                tick(rt,at+20,room)
                at+=20
            elif mode=="earlier_head":
                observe((26.1,54,314,1849))
                with rt.store.db:
                    rt.store.db.execute("UPDATE learned_refs SET body=?,seal=? WHERE room=?",(*old,room))
            elif mode=="tamper":
                with rt.store.db:
                    rt.store.db.execute("UPDATE learned_refs SET seal='broken'")
            elif mode=="deleted":
                with rt.store.db:
                    rt.store.db.execute("DELETE FROM learned_refs")
            elif mode=="format":
                data=json.loads(old[0])
                data["v"]+=1
                body=encode(data)
                seal=references._seal(rt.store,room,rt.gate.heads[room],body)
                with rt.store.db:
                    rt.store.db.execute("UPDATE learned_refs SET body=?,seal=?",(body,seal))
            elif mode=="wall":
                clock[0]+=1000*references.MAX_AGE_S
            elif mode=="rollback":
                clock[0]-=900000
            elif mode=="elapsed":
                at+=references.MAX_AGE_S+1
            elif mode=="edge":
                at=2+references.MAX_AGE_S-10
            if mode!="node":
                for _ in range(3 if mode=="repeated" else 1):
                    rt.__exit__(None,None,None)
                    rt=opened()
            if mode in ("node","both","invalid_sibling","active"):
                epoch+=rng.randint(1,5)
                q=0
            if mode=="invalid_sibling":
                assert not observe((26,101,311,1840)).learned
            if mode=="partial":
                assert not rt.monitor.rooms[SRC,room].baseline.samples
                c["immature_discarded"]+=1
            else:
                if mode in COMPATIBLE:
                    assert references_of(rt,room)==before
                for i in range(5):
                    snap=observe((33,53+i%3,570,1850+i))
                    assert not snap.learned
                    if mode in COMPATIBLE:
                        assert snap.baseline_ready and references_of(rt,room)==before
                    else:
                        assert not snap.baseline_ready and snap.severity=="UNKNOWN"
                if mode in COMPATIBLE:
                    if inc:
                        assert snap.severity=="CRITICAL" and inc==snap.incident_id
                        c["prior_peak_held"]+=1
                    else:
                        assert snap.severity=="WARNING"
                        c["warning_detected"]+=1
                    if mode=="pending":
                        assert rt.store.unresolved(room)==1
                    c["reference_matches"]+=1
                else:
                    expected={"elapsed":"expired","wall":"expired","rollback":"clock_rollback"}.get(mode,"invalid")
                    health=rt.health()
                    assert health["coverage_degraded"] and health["freshness"][room]["reference"]==expected
                    c[expected]+=1
            if mode in ADVERSE:
                assert observe((66,54,311,1849)).severity=="CRITICAL"
                c["absolute_override"]+=1
            c["cases"]+=1
        finally:
            if not rt.closed:
                rt.__exit__(None,None,None)


def percentiles(values):
    vals=sorted(values)
    return {str(q):round(vals[ceil(len(vals)*q/100)-1]/1e6,4) for q in (50,95,99)}


if __name__=="__main__":
    counters=Counter()
    results={}
    times,starts,sizes,identities=[],[],[],set()
    with tempfile.TemporaryDirectory(prefix="reference-controls-") as tmp:
        controls={m:control(Path(tmp),m) for m in ("steady","receiver_restart","device_restart","both")}
    for seed in SEEDS:
        for arm,mode in enumerate(COMPATIBLE+ADVERSE):
            outcomes=Counter()
            for n in range(TRIALS):
                index=arm*TRIALS+n
                with tempfile.TemporaryDirectory(prefix="fg3-ref-") as tmp:
                    try:
                        trial(Path(tmp),seed,index,mode,outcomes,times,starts,sizes,identities)
                    except Exception as exc:
                        finish("references_failure",dict(seed=seed,index=index,mode=mode,error=type(exc).__name__))
                        raise
            counters.update(outcomes)
            results[f"{seed}_{mode}"]=dict(outcomes)
        print(seed,counters,flush=True)
    assert len(identities)==counters["cases"]==1800 and counters["reference_matches"]==1000
    finish("references",dict(controls=controls,seeds=SEEDS,trials_per_seed_arm=TRIALS,totals=counters,
          per_arm=results,unique_histories=len(identities),verified=len(times),reopens=len(starts),
          verified_ms=percentiles(times),reopen_ms=percentiles(starts),
          max_training_payload_bytes=max(sizes),baseline_lifetime_s=references.MAX_AGE_S))
