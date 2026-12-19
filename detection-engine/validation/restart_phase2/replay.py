"""All original generative histories through the production FG3 runtime and SQLite."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import tempfile
import time

from support import (KEYS, ROOMS, SRC, RestartRuntime, config, finish, item, peak, reply, tick, wire)
from properties import trace, SEED, LENGTH
from lab import WIRE
from test_restart import tag


def run(seed):
    start=time.process_time()
    frames,schedule,_=trace(seed)
    c=Counter(verified_retired=0)
    high=Counter()
    alert_ids=set()
    with tempfile.TemporaryDirectory(prefix="fg3-replay-") as folder:
        cfg=config(Path(folder)/"test.sqlite")
        with RestartRuntime(cfg,KEYS) as rt:
            last=0
            for n,(k,_,room,index,data,critical,e) in enumerate(frames):
                while last<k:
                    last+=1
                    for r in ROOMS:
                        tick(rt,last*2.,r)
                _,_,_,_,generation,seq,ms,t,h,g,o=WIRE.unpack(data)
                raw=wire(e,seq,room,t,h,g,o,ms=ms)
                at=k*2+(n+1)*.0001
                prior_vulnerability=index>high[room] and schedule[min(k,LENGTH)-1][room]!=e
                high[room]=max(index,high[room])
                assert rt.process(item(raw,at)) is None
                requests=rt.requests()
                c["arrivals"]+=1
                c["critical_arrivals"]+=critical
                if critical:
                    alert_ids.add(rt.store._digest(room,raw.hex()))
                if prior_vulnerability:
                    c["old_advancing_retired"]+=1
                    c["old_advancing_retired_critical"]+=critical
                    assert requests
                # A compliant node replies only for its current sample.
                if requests and index==k:
                    assert generation==e==schedule[k-1][room]
                    snap=rt.process(item(reply(requests[0],raw),at+.00005))[0]
                    c["verified"]+=1
                    c["verified_retired"]+=schedule[min(k,LENGTH)-1][room]!=e
                    c["critical_verified"]+=critical
                    if critical:
                        assert snap.severity=="CRITICAL"
                elif requests:
                    c["no_current_response"]+=1
                    # Old valid MAC for this very sample under a different exchange.
                    # A signed historical proof must not release the new challenge.
                    old = bytes.fromhex(requests[0][5:].decode())[:-16]
                    body = b"FG3P"+old[4:36]+bytes(v^1 for v in old[36:])
                    assert rt.process(item(body+tag(room,body),at+.00005)) is None
                    c["historical_proof_rejections"]+=1
                    if critical:
                        assert rt.store.unresolved(room)>0
            assert c["verified"]==rt.counts["fg3_verified"] and not c["verified_retired"]
            assert c["historical_proof_rejections"]==rt.counts["fg3_unmatched_proof"]
            c["journal_occurrences"]=rt.store.db.execute(
                "SELECT coalesce(sum(occurrences),0) FROM evidence WHERE critical=1").fetchone()[0]
            assert c["journal_occurrences"]==c["critical_arrivals"]
            heads=dict(rt.gate.heads)
            active={room:s.incident for (_,room),s in rt.monitor.rooms.items()}
        with RestartRuntime(cfg,KEYS) as rt:
            assert heads==rt.gate.heads and not rt.gate.pending
            assert {room:s.incident for (_,room),s in rt.monitor.rooms.items()}==active
            assert {k for k, in rt.store.db.execute("SELECT id FROM evidence WHERE critical=1")}==alert_ids
            c["unique_critical_bodies"]=len(alert_ids)
            c["unresolved_after_reopen"]=sum(rt.store.unresolved(r) for r in ROOMS)
            c["reopens"]=1
    return c,time.process_time()-start,peak()


if __name__=="__main__":
    results=Counter()
    cpu=mem=0
    with ProcessPoolExecutor(3) as pool:
        for row,seconds,mib in pool.map(run,range(SEED,SEED+480),chunksize=4):
            results.update(row)
            cpu+=seconds
            mem=max(mem,mib)
    assert results["arrivals"]==140546 and results["old_advancing_retired"]==144
    assert results["old_advancing_retired_critical"]==19 and results["critical_verified"]==15012
    finish("replay",dict(counts=results,first_seed=SEED,seeds=480,workers=3,
                         worker_cpu_s=round(cpu,4),peak_worker_mib=mem))
