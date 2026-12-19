"""Firmware-like early reboot sweep with ten minutes of MQ-2 warmup and 20 s outage."""
from common import ROOMS, finish, start
from bench import SRC, config, item
from detection_engine.runtime import Input, Runtime
from pathlib import Path
import tempfile

ROOM = ROOMS[0]


def trial(head, db=None):
    cfg = config(db, mode="rule")
    first = Runtime(cfg)
    with first:
        for seq in range(1,head+1):
            first.process(item(ROOM,seq,seq*2,gas=-1))
        for delta in range(2,21,2):
            first.process(Input(SRC,head*2+delta,silent_room=ROOM))
        assert first.monitor.rooms[SRC,ROOM].health=="OFFLINE"
        if db is None:
            return after(first,head)
    with Runtime(cfg) as resumed:
        return after(resumed,head)


def after(rt,head):
    accepted = first_critical = None
    for seq in range(1,max(10,head+1)+1):
        at=head*2+20+seq*2
        out=rt.process(item(ROOM,seq,at,66 if seq<=10 else None,-1))
        rt.process(Input(SRC,at,silent_room=ROOM))
        if out:
            if accepted is None:
                accepted=seq
            if out[0].severity=="CRITICAL" and first_critical is None:
                first_critical=seq
        if accepted is not None and seq>=10:
            break
    return dict(head=head,first_accepted=accepted,first_critical=first_critical,
                ignored=rt.counts["ignored_temporal"])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    env=start()
    # Run through the full critical window even if the prior head was below ten.
    trials=[trial(i) for i in range(1,131)]
    with tempfile.TemporaryDirectory(prefix="fg-d04-reboot-") as directory:
        verified=[trial(i,Path(directory)/f"cold-{i}.sqlite") for i in (9,10,64,65,66)]
    assert all(x==trials[x["head"]-1] for x in verified)
    misses=[x["head"] for x in trials if x["first_critical"] is None]
    finish(env,"restart.json",dict(tested_heads=[1,130],critical_samples=10,
        missed_heads=misses,miss_count=len(misses),reopen_checks=verified,
        largest_ignored=max(x["ignored"] for x in trials)))
