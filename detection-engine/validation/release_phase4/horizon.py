"""3,888,000 in-memory rule evaluations. A distinct sparse trial uses real FG3 SQLite."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, UTC
from pathlib import Path
from random import Random
from time import perf_counter_ns, process_time
import tempfile
from study import KEYS, ROOMS, SRC, RestartRuntime, config, finish, item, peak, send, tick, wire
from detection_engine.monitor import Monitor
from detection_engine.contract import Values, validate
from detection_engine.settings import Settings, Polarity
from scenarios import quantiles

SEED=401172
HOURS=(24,72,168,720)


def dense(idx):
    start=process_time()
    rng=Random(SEED+idx)
    room=ROOMS[idx]
    now=datetime(2026,1,1,tzinfo=UTC)
    mon=Monitor(Settings(capacity=3,polarity=Polarity.FALLING))
    results={}
    counts=Counter()
    timings=[]
    ident=None
    for h in range(720):
        hot_at=rng.randrange(20,1740)
        for t in range(1800):
            before=perf_counter_ns() if t%202==0 else 0
            step=h*1800+t
            q=step%10800+1
            at=(step+1)*2.
            delta=t-hot_at
            hot=0<=delta<3
            data=Values(room,q,66. if hot else 26+(2*(t%2)+rng.randrange(2))*.1,
                        106. if delta==1 else 52+t%3,-1 if delta==4 else 310+t%11,1840+t%13)
            event=validate(data,SRC,now)
            status="first" if step==0 else "verified_restart" if q==1 else "next"
            snap=mon.observe(event,at,verified_order=(status,0),requested_at=at-.02)
            if before:
                timings.append(perf_counter_ns()-before)
            counts["evaluations"]+=1
            counts["restarts"]+=status=="verified_restart"
            if hot:
                assert snap.severity=="CRITICAL" and snap.incident_id
                counts["hot"]+=1
                if delta==0:
                    assert not ident and snap.transition.action=="open"
                    ident=snap.incident_id
            if 0<=delta<=8:
                assert ident==snap.incident_id
            if "RECOVERY_PROVISIONAL" in snap.reasons:
                counts["provisional"]+=1
                assert delta==8
            if snap.transition and snap.transition.action in ("open","close"):
                counts[snap.transition.action]+=1
                if snap.transition.action=="close":
                    assert delta==9 and ident==snap.transition.incident_id
                    ident=None
        assert ident is None and counts["open"]==counts["close"]==h+1
        if h+1 in HOURS:
            results[h+1]=dict(counts=dict(counts),sampled_latency_ms=quantiles(timings),
                              timed=len(timings),peak_mib=peak(),cpu_s=round(process_time()-start,2))
    return results


def sparse(p):
    path=p/"sparse"
    cfg=config(path)
    ids={}
    results={}
    for day in range(30):
        with RestartRuntime(cfg,KEYS) as rt:
            for hour in range(24*day,24*day+24):
                for i,r in enumerate(ROOMS):
                    at=hour*3600.+1
                    inc=send(rt,wire(hour+1,1,r,t=66),at).incident_id
                    assert inc and ids.setdefault(r,inc)==inc
                    rt.process(item(wire(hour+1,2,r,t=66),at+2))
                    rt.requests()
                    tick(rt,at+4,r)
                    for q in range(3,10):
                        s=send(rt,wire(hour+1,q,r,g=310+q),at+2*q)
                        assert s.incident_id==inc and s.severity=="CRITICAL"
                    tick(rt,at+50,r)
                    assert rt.monitor.rooms[SRC,r].incident==inc
        with RestartRuntime(cfg,KEYS) as rt:
            hours=(day+1)*24
            n=sum(rt.store.unresolved(r) for r in ROOMS)
            assert n==hours*3 and rt.health()["active"]==3
            if hours in HOURS:
                results[hours]=dict(active=3,unresolved=n,db_bytes=path.stat().st_size,
                                    **rt.store.counts())
    return results


if __name__=="__main__":
    with ProcessPoolExecutor(2) as pool:
        jobs=[pool.submit(dense,i) for i in range(3)]
        with tempfile.TemporaryDirectory(prefix="fg4-week-") as tmp:
            actual=sparse(Path(tmp))
        print("sparse complete",actual,flush=True)
        results=[job.result() for job in jobs]
    totals={h:dict(sum((Counter(r[h]["counts"]) for r in results),Counter())) for h in HOURS}
    assert totals[720]["evaluations"]==3888000 and totals[720]["close"]==2160
    finish("horizon",dict(dense=totals,rooms=results,sparse=actual,first_seed=SEED,workers=2,
           model="dense verified order plus Monitor only, sparse is authenticated SQLite"))
