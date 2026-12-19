"""Competing transport policies and the limits of using anonymous IDs and elapsed time."""
from collections import Counter
from itertools import product
from random import Random
import sys
from time import perf_counter

from lab import R, ROOMS, Lab, SRC, decision, finish, sample, start
from detection_engine.delivery import envelopes


class ReservedCounter:
    """Abstract stored upper bound. A boot must abandon any unspent previous block."""
    def __init__(self,size):
        self.size=size
        self.end=self.value=self.writes=0

    def allocate(self,power_cycle):
        if power_cycle:
            self.value=self.end
        if self.value==self.end:
            self.end+=self.size
            self.writes+=1
        self.value+=1
        return self.value


def blocks():
    results=[]
    for size in (1,32,256,1024):
        uninterrupted=ReservedCounter(size)
        for i in range(43200):
            assert uninterrupted.allocate(i==0)==i+1
        invisible=reboots=0
        for previous_length in range(1,1025):
            x=ReservedCounter(size)
            for i in range(previous_length):
                before=x.allocate(i==0)
            after=x.allocate(True)
            assert before<after
            invisible+=after==before+1
            reboots+=1
        results.append(dict(size=size,daily_reservations=uninterrupted.writes,
                            reboots=reboots,adjacent_across_reboot=invisible))
    return results


def challenge():
    """One unbuffered response round attempted before each sample. Two independent legs."""
    results=[]
    for loss in (0,.1,.3,.5,.8):
        rng=Random(4187)
        total=10000
        gaps=Counter()
        attempts=0
        for _ in range(total):
            pairs=[(rng.random(),rng.random()) for _ in range(10)]
            wait=next((k for k,(a,b) in enumerate(pairs) if a>=loss and b>=loss),10)
            gaps[wait]+=1
            attempts+=min(wait+1,10)
        results.append(dict(leg_loss=loss,trials=total,first=gaps[0],
                            missed=gaps[10],mean_attempts=attempts/total,
                            analytical_miss_probability=(1-(1-loss)**2)**10))
    return results


def permutations():
    # Order A<B<C always holds at emission. At arrival compare against max emitted
    # coordinate observed so far, which is inferable only with ordered information.
    import itertools
    rows=Counter()
    for script in itertools.permutations([(e,q) for e in (1,2,3) for q in (1,2)]):
        high=None
        current=None
        seen=set()
        qmax=0
        for e,q in script:
            actual=high is None or (e,q)>high
            ordered=decision(high,e,q) in ("first","reset","forward")
            random_id=(current==e and q>qmax) or e not in seen
            if random_id:
                current,qmax=e,q
                seen.add(e)
            rows["anonymous_false_accept"]+=random_id and not actual
            rows["anonymous_false_reject"]+=actual and not random_id
            rows["ordered_mismatch"]+=ordered!=actual
            rows["deliveries"]+=1
            if actual:
                high=(e,q)
        rows["schedules"]+=1
    assert rows["ordered_mismatch"]==0
    return rows


def legacy_ambiguity():
    # A newly restarted device emits exactly the same measurement bytes as the
    # first accepted observation of the old device. Arrival time alone is equal too.
    rows=[]
    for gap in (2,6,14,22,600):
        results=[]
        for truth in ("reboot","delayed_duplicate"):
            with Lab("legacy") as rt:
                first=rt.send(1,sample(1,2,t=66))
                for q in range(2,11):
                    rt.send(1,sample(q,2*q,g=310+q))
                assert first and rt.rt.health()["active"]==0
                rt.tick(R,20+gap)
                out=rt.send(2 if truth=="reboot" else 1,sample(1,20+gap,t=66))
                results.append(bool(out))
        assert results==[False,False]
        rows.append(dict(gap_s=gap,observed=results,accept_if_silent_14s=[gap>=14]*2))
    return rows


def identity():
    # Same acquisition label and host coordinates in independent synthetic trials.
    # Deliberately compare existing envelopes, without dispatching or modifying them.
    samples=[]
    for e,t in ((1,26),(2,66)):
        with Lab() as rt:
            x=sample(1,2,t=t)
            snap,advice=rt.send(e,x)
            msgs=list(envelopes(rt.rt.monitor.rooms[SRC,R],snap,x.event.reading,advice,None,True))
            samples.append(next(m for m in msgs if m["kind"]=="telemetry"))
    assert samples[0]!=samples[1] and samples[0]["idempotency_key"]==samples[1]["idempotency_key"]
    return dict(same_key_different_content_across_independent_trials=True)


if __name__=="__main__":
    env=start()
    finish(env,"comparison.json",dict(blocks=blocks(),response=challenge(),response_seed=4187,
           anonymous=permutations(),legacy=legacy_ambiguity(),envelope=identity()))
