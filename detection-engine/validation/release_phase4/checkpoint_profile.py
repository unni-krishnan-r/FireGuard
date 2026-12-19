"""Transport and durable storage costs, pinned hybrid mode, disposable paths only."""
from dataclasses import replace
from pathlib import Path
import tempfile
from time import perf_counter, perf_counter_ns, process_time
from study import KEYS, ROOMS, MODEL, PIN, RestartRuntime, config, finish, item, reply, wire
from horizon import sparse
from scenarios import quantiles


def profile(folder):
    path=folder/"verified"
    cfg=replace(config(path),mode="hybrid",model=MODEL,trusted_sha256=PIN)
    lat=[]
    signals=[]
    start=perf_counter()
    cpu=process_time()
    with RestartRuntime(cfg,KEYS) as rt:
        for q in range(1,5401):
            for r in ROOMS:
                hot=60<=q%450<64
                packet=wire(1,q,r,t=66 if hot else 26+(q%5-2)/6,
                            h=53+q%3,g=310+q%11,o=1850+q%19)
                at=q*2.
                t=perf_counter_ns()
                assert rt.process(item(packet,at-.02)) is None
                first=perf_counter_ns()-t
                proof=reply(rt.requests()[0],packet)
                t=perf_counter_ns()
                snap=rt.process(item(proof,at))[0]
                lat.append(first+perf_counter_ns()-t)
                if hot:
                    signals.append(first)
                    assert snap.severity=="CRITICAL" and snap.incident_id
        seconds=perf_counter()-start
        cpu=process_time()-cpu
        assert rt.counts["open"]==rt.counts["close"]==36
        assert rt.store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert not any(rt.store.unresolved(r) for r in ROOMS)
        counts=rt.store.counts()
        files={f.name:f.stat().st_size for f in folder.glob("verified*")}
    size=path.stat().st_size
    start=perf_counter()
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.store.counts()==counts
    return dict(evaluations=len(lat),critical=len(signals),simulated_hours=3,opens=36,closes=36,
                latency_ms=quantiles(lat),signal_ms=quantiles(signals),storage_bytes=files,
                closed_bytes=size,integrity="ok",counts=counts,loop_wall_s=round(seconds,4),
                loop_cpu_s=round(cpu,4),per_second=round(len(lat)/seconds,3),
                reopen_s=round(perf_counter()-start,4))


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg4-profile-") as folder:
        full=profile(Path(folder))
        print(full,flush=True)
        thirty=sparse(Path(folder))
    finish("checkpoint_profile",dict(three_hours=full,sparse=thirty))
