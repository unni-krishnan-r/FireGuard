"""Original engine-level sweep, then a wider finite-grid transport experiment."""
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

from lab import (ENGINE, Lab, MOD, R, SRC, History, Tracker, decision, finish,
                 sample, start)


def original(head,policy,path=None,skip=0):
    def suffix(rt):
        if policy=="lease":
            assert rt.grant(R)==2
        first=critical=None
        ignored=0
        for seq in range(1+skip,max(10,head+1)+1):
            t=head*2+20+seq*2
            answer=rt.send(2,sample(seq,t,t=66 if seq<=10 else None))
            rt.tick(R,t)
            if answer is None:
                ignored+=1
            else:
                if first is None:
                    first=seq
                if answer[0].severity=="CRITICAL" and critical is None:
                    critical=seq
            if first is not None and seq>=10:
                break
        return dict(head=head,first_accepted=first,first_critical=critical,ignored=ignored)

    with Lab(policy,path) as rt:
        if policy=="lease":
            assert rt.grant(R)==1
        for seq in range(1,head+1):
            assert rt.send(1,sample(seq,seq*2))
        for delta in range(2,21,2):
            rt.tick(R,head*2+delta)
        assert rt.rt.monitor.rooms[SRC,R].health=="OFFLINE"
        if not path:
            return suffix(rt)
    with Lab(policy,path) as rt:
        return suffix(rt)


def compact(rows):
    missed=[x["head"] for x in rows if x["first_critical"] is None]
    return dict(n=len(rows),misses=len(missed),immediate=sum(x["first_critical"]==1 for x in rows),
                max_ignored=max(x["ignored"] for x in rows),missed_heads=missed)


def grid():
    # A full recent contiguous history is equivalent to the accepted prefix for these heads.
    # Near uint32 max / half range deliberately use finite suffixes rather than billions of rows.
    heads=list(range(1,1025))+[4096,65535,1_000_000,MOD//2-1,MOD//2,MOD//2+1,MOD//2+2,
                               MOD-100,MOD-3,MOD-2,MOD-1]
    losses=(0,1,2,5,9,16,31)
    durations=(1,2,5,10,30,66,128)
    total=Counter()
    table=[]
    for lost in losses:
        rows={n:Counter() for n in durations}
        for h in heads:
            t=Tracker()
            t.histories[SRC,R]=History(h,set(range(max(1,h-64),h+1)))
            new=lost+1
            old=None
            for q in range(new,129):
                status,_=t.observe(SRC,R,q)
                if status not in ("late_fill","duplicate","out_of_order"):
                    old=q
                    break
            assert decision((5,h),6,new)=="reset"
            assert decision((5,h),6,new,"lease",6)=="reset"
            for length,out in rows.items():
                if new>length:
                    out["unobservable"]+=1
                else:
                    out["observable"]+=1
                    out["legacy_missed"]+=int(old is None or old>length)
                    out["legacy_delayed_or_missed"]+=int(old!=new)
                    out["ordered_first"]+=1
                    out["confirmed_lease_first"]+=1
        for duration,out in rows.items():
            total.update(out)
            table.append(dict(first_lost=lost,pulse_samples=duration,**out))
    return dict(head_count=len(heads),total_cases=len(heads)*len(losses)*len(durations),
                counts=total,by_loss_and_length=table)


if __name__=="__main__":
    env=start()
    prior=json.loads((ENGINE/"validation/d04/results/restart.json").read_text())
    repeat=json.loads((Path(sys.argv[1])/"restart.json").read_text())
    assert {k:v for k,v in prior.items() if k!="environment"}=={
        k:v for k,v in repeat.items() if k!="environment"}
    original_runs={}
    for mode in ("legacy","ordered","lease"):
        output=[original(i,mode) for i in range(1,131)]
        original_runs[mode]=compact(output)
        if mode=="legacy":
            assert original_runs[mode]["missed_heads"]==prior["missed_heads"]
            assert [output[x["head"]-1] for x in prior["reopen_checks"]]==prior["reopen_checks"]
        else:
            assert original_runs[mode]["immediate"]==130
    with tempfile.TemporaryDirectory(prefix="fg-restart-sweep-") as d:
        db_checks=[original(i,"ordered",Path(d)/f"test-{i}.sqlite") for i in (9,10,64,65,66)]
        assert all(x["first_critical"]==1 for x in db_checks)
    loss={}
    for policy in ("legacy","ordered","lease"):
        tests=[original(i,policy,skip=1) for i in range(1,131)]
        loss[policy]=dict(missed=sum(x["first_critical"] is None for x in tests),
                          first_delivered=sum(x["first_critical"]==2 for x in tests))
        if policy!="legacy":
            assert loss[policy]["first_delivered"]==130
    finish(env,"sweep.json",dict(original_reproduced=True,original=original_runs,
           first_packet_lost=loss,sqlite_reopen=db_checks,transport=grid()))
