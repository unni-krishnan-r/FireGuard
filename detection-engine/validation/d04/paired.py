"""Second pass: replay individual rooms in isolation and compare to the three-room summary."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import logging
from pathlib import Path
import sys
import time

from common import MODEL, PIN, ROOMS, SOURCE, finish, start, summary
from simulation import (REPS, TICKS, SEED, TRIPLES, MATCHED, SETTINGS, ARMS, schedule,
                        Source, Runtime, Config, Input, decode)


def single(room,family,seed):
    intervals,frames=schedule(family,seed,room)
    src=Source(SOURCE,True)
    edges=defaultdict(list)
    previous=defaultdict(bool)
    observations=[]
    counts=Counter()
    with Runtime(Config(settings=SETTINGS,mode="hybrid",model=MODEL,trusted_sha256=PIN)) as rt:
        for i in range(TICKS):
            for n,(_,raw) in enumerate(frames.get(i,[(i,None)])):
                t=2*i+.01*n
                if not raw:
                    rt.process(Input(src,t,silent_room=room))
                    continue
                event,=decode(src,(raw,))
                out=rt.process(Input(src,t,event))
                if not out:
                    continue
                snap,advice=out
                flags=dict(watch=bool(snap.incident_id),rule=advice.rule_review,
                           hybrid=advice.hybrid_review,ml=advice.ml_review)
                observations.append((t,flags))
                counts["rows"]+=1
                for arm,flag in flags.items():
                    if flag and not previous[arm]:
                        edges[arm].append(t)
                    previous[arm]=flag
                    if arm in ARMS:
                        y=any(2*a<=t<2*b for a,b in intervals)
                        cell=("tp" if flag else "fn") if y else ("fp" if flag else "tn")
                        counts[arm+"_"+cell]+=1
        assert rt.advisor.model and not rt.advisor.failures
    events=[]
    for a,b in intervals:
        matches={}
        for arm in (*ARMS,"watch"):
            first=next((t for t in edges[arm] if 2*a<=t<2*b),None)
            matches[arm]=None if first is None else first-2*a
            if first is None and any(f[arm] for t,f in observations if 2*a<=t<2*b):
                counts[arm+"_overlap_only"]+=1
            counts[arm+"_matched"]+=int(first is not None)
        events.append(matches)
    return frames,counts,events


def main():
    env=start()
    original=json.loads((Path(sys.argv[1])/"simulation.json").read_text())
    c=defaultdict(Counter)
    paired=Counter()
    signal=sha256()
    delta=[]
    bins=defaultdict(Counter)
    for rep in range(REPS):
        wire=sha256()
        for group,triple in enumerate(TRIPLES):
            rooms=ROOMS[rep%3:]+ROOMS[:rep%3]
            streams=[]
            outcomes=[]
            for k,(room,name) in enumerate(zip(rooms,triple)):
                seed=SEED+rep*100+(0 if name in MATCHED else group*3+k+1)
                frames,counts,events=single(room,name,seed)
                c[name].update(counts)
                streams.append(frames)
                for m in events:
                    r,h=m["rule"],m["hybrid"]
                    key="both" if r is not None and h is not None else (
                        "rule_only" if r is not None else "hybrid_only" if h is not None else "neither")
                    paired[key]+=1
                    if key=="both":
                        delta.append(h-r)
                    for arm,delay in m.items():
                        bins[arm]["miss" if delay is None else "0-4" if delay<=4 else
                                  "4-10" if delay<=10 else "10-20" if delay<=20 else ">20"]+=1
                    outcomes.append(m)
            if group==0:
                assert len(outcomes)==3
                for arm in (*ARMS,"watch"):
                    paired[arm+"_all_three"]+=all(m[arm] is not None for m in outcomes)
            for i in range(TICKS):
                for frames in streams:
                    for _,raw in frames.get(i,[(i,None)]):
                        wire.update(raw or b"tick\n")
        signal.update(wire.digest())
    assert signal.hexdigest()==original["input_sha256_of_block_hashes"]
    checks=0
    keep={}
    for name,counts in c.items():
        for key in ["rows"]+[a+"_"+x for a in ARMS for x in ("tp","tn","fp","fn","matched")]:
            assert counts[key]==original["by_family"][name].get(key,0), (name,key)
            checks+=1
        keep[name]={k:v for k,v in counts.items() if "overlap" in k or k=="watch_matched"}
    finish(env,"paired.json",dict(input_hash_match=True,matched_family_counters=checks,
        joint=paired,hybrid_minus_rule_seconds_both=summary(delta),delay_bands=bins,
        overlap_and_watch=keep))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    logging.disable(logging.WARNING)
    main()
