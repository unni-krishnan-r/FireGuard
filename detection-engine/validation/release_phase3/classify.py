"""Join the independently classified timeline to every unresolved SQL body, including repeats."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from common import RestartRuntime, finish, wire
from properties import trace, SEED, LENGTH
from lab import WIRE
import replay


def study(seed):
    frames,schedule,_=trace(seed)
    head=Counter()
    high=Counter()
    expected={}
    result=Counter()
    for k,_,r,i,data,hot,e in frames:
        if hot and i>head[r] and i!=k:
            _,_,_,_,_,seq,ms,t,h,g,o=WIRE.unpack(data)
            raw=wire(e,seq,r,t,h,g,o,ms=ms).hex()
            age=("tail" if k>LENGTH else "retired" if schedule[k-1][r]!=e else "current")
            expected.setdefault(raw, (r,i,age,"ahead" if i>high[r] else "behind"))
        high[r]=max(i,high[r])
        if k==i:
            head[r]=i

    class Inspector(RestartRuntime):
        def __exit__(self, typ, *args):
            try:
                if typ is None and self.store.session==2:
                    unresolved=self.store.db.execute(
                        "SELECT body,room,first_cause,occurrences FROM evidence WHERE unresolved=1").fetchall()
                    assert {row[0] for row in unresolved}==set(expected)
                    for raw,room,cause,n in unresolved:
                        r,i,age,relative=expected[raw]
                        assert r==room
                        passed=head[r]>i
                        result[age+"_"+relative+("_passed" if passed else "_open")]+=1
                        result["cause_"+cause]+=1
                        result["passed" if passed else "no_later_head"]+=1
                        result["occurrences"]+=n
                        result["bodies"]+=1
            finally:
                super().__exit__(typ,*args)
    replay.RestartRuntime=Inspector
    stats,cpu,rss=replay.run(seed)
    assert result["bodies"]==stats["unresolved_after_reopen"]
    return result,cpu,rss


if __name__=="__main__":
    counts=Counter()
    peak=cpu=0
    with ProcessPoolExecutor(3) as pool:
        for result,elapsed,rss in pool.map(study,range(SEED,SEED+480),chunksize=4):
            counts.update(result)
            cpu+=elapsed
            peak=max(peak,rss)
    assert counts["bodies"]==250 and counts["passed"]==209
    finish("classify",dict(counts=counts,first_seed=SEED,seeds=480,workers=3,
                         replay_cpu_s=round(cpu,3),peak_worker_mib=peak))
