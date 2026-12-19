"""Fixed-seed generative properties. Oracle uses original sample ordinals, never seq comparisons."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import logging
from random import Random
import time

from lab import Lab, ROOMS, R, SRC, Tracker, decision, finish, gateway, parse, start, wire
import psutil


def peak():
    info=psutil.Process().memory_info()
    return round(getattr(info,"peak_wset",info.rss)/2**20,2)

SEED=14270000
N=480
LENGTH=96
WORKERS=3


def trace(seed):
    rng=Random(seed)
    pending=[]
    live={r:[0,0] for r in ROOMS}
    counts=Counter()
    schedule=[]
    for ordinal in range(1,LENGTH+1):
        simultaneous=ordinal in (1,32,33,72)
        for room in ROOMS:
            if simultaneous or rng.random()<.045:
                live[room][0]+=1
                live[room][1]=0
                counts["generations"]+=1
            live[room][1]+=1
            epoch,seq=live[room]
            temp=66 if rng.random()<(.5 if seq<=2 else .1) else 25+ordinal%6/10
            humidity=110 if rng.random()<.05 else 51+ordinal%4
            if rng.random()<.06:
                temp=humidity=float("nan")
            data=wire(room,epoch,seq,temp,humidity,-1,1900+ordinal%23)
            if 50<=ordinal<=54 or rng.random()<.1:
                counts["lost"]+=1
                continue
            lag=rng.randint(1,14) if rng.random()<.18 else 0
            pending.append((ordinal+lag,rng.random(),room,ordinal,data,temp==66,epoch))
            if rng.random()<.19:
                pending.append((ordinal+lag+rng.randint(0,20),rng.random(),room,ordinal,data,temp==66,epoch))
                counts["extra_sends"]+=1
        schedule.append({r:e for r,(e,q) in live.items()})
    return sorted(pending),schedule,counts


def run(seed):
    logging.disable(logging.CRITICAL)
    t0=time.process_time()
    frames,schedule,c=trace(seed)
    digest=sha256()
    highest=Counter()
    observed_epoch=Counter()
    lease_high=Counter()
    previous_tick=0
    with Lab("ordered") as ordered,Lab("lease") as lease,Lab("legacy") as legacy:
        for n,(tick,_,room,ordinal,data,critical,actual_boot) in enumerate(frames):
            while previous_tick<tick:
                previous_tick+=1
                for r in ROOMS:
                    if previous_tick<=LENGTH:
                        e=schedule[previous_tick-1][r]
                        if e>lease.leases[r].issued:
                            assert lease.grant(r)==e
                    for rt in (ordered,lease,legacy):
                        rt.tick(r,previous_tick*2)
            # A fresh stateless Gateway on every call, including reconnects.
            raw=gateway(data,room)
            digest.update(f"{tick} ".encode()+raw)
            e,x=parse(raw,tick*2+(n+1)*.0001)
            assert e==actual_boot and x.event.reading.room==room
            fresh=ordinal>highest[room]
            current=actual_boot==schedule[min(tick,LENGTH)-1][room]
            wanted=current and ordinal>lease_high[room]
            gap_before_first=actual_boot>observed_epoch[room] and x.event.reading.seq>1
            c["received"]+=1
            c["ordered_oracle_fresh"]+=fresh
            c["nonadvancing"]+=not fresh
            c["retired_before_new_epoch_observed"]+=fresh and not current
            c["first_observed_with_prefix_loss"]+=gap_before_first
            c["critical_current_new"]+=fresh and critical and current
            before=dict(ordered.heads)
            result=ordered.send(e,x)
            confirmed=lease.send(e,x)
            old=legacy.send(e,x)
            assert bool(result)==fresh, (seed,n,"ordinal oracle")
            assert bool(confirmed)==wanted, (seed,n,"lease oracle")
            assert all(ordered.heads.get(r)==before.get(r) for r in ROOMS if room!=r)
            if result:
                assert ordered.heads[room]==(e,x.event.reading.seq)
                highest[room]=ordinal
                observed_epoch[room]=e
                if critical:
                    assert result[0].severity=="CRITICAL"
                    c["ordered_critical_evaluated"]+=1
                    c["ordered_late_prior_boot_critical"]+=not current
            else:
                assert before==ordered.heads
            if confirmed:
                lease_high[room]=ordinal
                if critical:
                    assert confirmed[0].severity=="CRITICAL"
                    c["lease_critical_evaluated"]+=1
            if fresh and current and critical:
                assert confirmed and result
                c["legacy_current_critical_ignored"]+=old is None
                c["legacy_current_critical_ignored_while_no_incident"]+=(
                    old is None and legacy.rt.monitor.rooms[SRC,room].incident is None)
            if old:
                c["legacy_accepted_nonadvancing"]+=not fresh
                c["legacy_accepted_retired"]+=not current
            for rt,value in ((ordered,result),(lease,confirmed)):
                if value and value[0].transition:
                    assert value[0].transition.room==room
                    c["attribution_checks"]+=1
        assert c["received"]==c["ordered_oracle_fresh"]+c["nonadvancing"]
    return c,digest.digest(),time.process_time()-t0,peak()


def finite():
    # Exhaustive streams of 6 symbols chosen from five identities. Model is a max over
    # the set of prior synthetic ordinals, independent of the candidate implementation.
    symbols=[(1,1),(1,2),(1,4),(2,1),(2,2)]
    n=ops=bad=0
    for script in product(range(5),repeat=6):
        seen=set()
        cursor=None
        legacy=Tracker()
        for value in script:
            e,q=symbols[value]
            advance=not seen or value>max(seen)
            result=decision(cursor,e,q)
            assert (result in ("first","reset","forward"))==advance
            if advance:
                cursor=(e,q)
            seen.add(value)
            assert cursor==symbols[max(seen)]
            status,_=legacy.observe(SRC,R,q)
            bad+=int((status not in ("late_fill","out_of_order","duplicate"))!=advance)
            ops+=1
        n+=1
    return dict(streams=n,decisions=ops,legacy_disagreements=bad,ordered_disagreements=0)


if __name__=="__main__":
    env=start()
    c=Counter()
    h=sha256()
    cpu=rss=0
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        for counts,d,seconds,mem in pool.map(run,range(SEED,SEED+N),chunksize=4):
            c.update(counts)
            h.update(d)
            cpu+=seconds
            rss=max(mem,rss)
    finish(env,"properties.json",dict(first_seed=SEED,seeds=N,workers=WORKERS,
           ticks_per_room=LENGTH,rooms=3,scheduled=N*LENGTH*3,counts=c,finite=finite(),
           trace_fingerprint=h.hexdigest(),worker_cpu_s=round(cpu,3),largest_worker_mib=rss,
           oracle_mismatches=0))
