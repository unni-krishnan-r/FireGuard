"""Independent ordinal oracle. No calls to operational ordering or proof issuance."""
from collections import Counter
import json
from pathlib import Path
from random import Random
import sys

from support import A, finish
from properties import trace


def load(folder,name):
    return json.loads((folder/(name+".json")).read_bytes())


def stable(obj):
    # Remove only OS, scheduling and measurement fields. Retain seeds, outcomes and all input hashes.
    if isinstance(obj,dict):
        return {k:stable(v) for k,v in obj.items() if k not in
                ("environment","send_us","worker_cpu_s","largest_worker_mib","pytest_seconds")}
    if isinstance(obj,list):
        return [stable(v) for v in obj]
    return obj


def repeat(folder):
    counts={}
    for name in ("restart","sweep","properties","adversarial","recovery","comparison","controls","link"):
        before,after=load(A/"results",name),load(folder/"reproduced",name)
        assert stable(before)==stable(after),name
        counts[name]=True
    for name in ("burst.svg","tradeoffs.svg"):
        assert (A/"results"/name).read_bytes()==(folder/"reproduced"/name).read_bytes()
        counts[name]=True
    return counts


def predict(seed):
    frames,schedule,_=trace(seed)
    rng=Random(seed ^ 0xF300)
    seen=Counter()
    accepted=Counter()
    pending={}
    outcome=Counter()
    clean=Counter()
    for tick,_,room,index,data,hot,boot in frames:
        prior=seen[room]
        now=schedule[min(tick,len(schedule))-1][room]
        if index>prior:
            seen[room]=index
            if boot!=now:
                clean["ordered_retired"]+=1
                clean["ordered_retired_critical"]+=hot
            elif hot:
                clean["advancing_current_critical"]+=1
                clean["still_latest_critical"]+=index==tick
        current=index==tick
        loss=rng.random()
        corrupt=rng.random()<.011
        # Same proposed replay schedule, rejected without consulting packet tags.
        if accepted[room] and rng.random()<.12:
            outcome["replayed_proof"]+=1
        outcome["arrivals"]+=1
        outcome["critical_arrivals"]+=hot
        outcome["retired"]+=boot!=now
        if corrupt:
            outcome["corrupted"]+=1
            continue
        if index<=accepted[room] or (room in pending and pending[room][0]==tick
                                     and pending[room][1]>=index):
            continue
        pending[room]=(tick,index)
        outcome["pending"]+=1
        if not current:
            outcome["no_longer_latest"]+=1
        elif loss<.08:
            outcome["challenge_lost"]+=1
        elif loss<.15:
            outcome["proof_lost"]+=1
        else:
            accepted[room]=index
            outcome["verified"]+=1
            outcome["verified_critical"]+=hot
            del pending[room]
    return outcome,clean


if __name__=="__main__":
    folder=Path(sys.argv[1])
    checked=repeat(folder)
    result=load(folder/"final","transport")
    total=Counter()
    overlap=Counter()
    for i in range(result["seeds"]):
        predicted,control=predict(result["first_seed"]+i)
        total.update(predicted)
        if i<480:
            overlap.update(control)
    assert overlap["ordered_retired"]==144 and overlap["ordered_retired_critical"]==19
    assert overlap["advancing_current_critical"]==15234
    assert all(result["total"][k]==v for k,v in total.items()),total
    finish("independent",dict(reproduction=checked,predicted=total,phase1_overlap=overlap,
                              matched_counts=len(total)))
