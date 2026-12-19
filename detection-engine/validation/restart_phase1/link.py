"""Synthetic serial chunk and Gateway boundary probes. Explicit memory-only opener."""
from dataclasses import replace
import logging
from lab import Lab, ROOMS, R, SRC, finish, gateway, parse, start, wire
from detection_engine.runtime import serial_inputs
from detection_engine.stream import Framer


class Script:
    def __init__(self,batches):
        self.batches=iter(batches)
        self.t=0
        self.opens=0

    def __call__(self,**options):
        assert options["port"]=="IN_MEMORY_ONLY"
        self.opens+=1
        self.events=iter(next(self.batches))
        self.is_open=True
        return self

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.is_open=False

    def clock(self):
        self.t+=.00001
        return self.t

    def read(self,n):
        event=next(self.events,None)
        if not event:
            raise OSError("synthetic connection boundary")
        t,body=event
        self.t=max(t,self.t)
        return body[:n]


def legacy(reboot):
    prefix=[(i*2,f"DATA,{R},{i},25.0,54.0,-1,1850\n".encode()) for i in range(1,21)]
    # Disconnect mid-frame; a boot banner must never be joined to that prefix.
    batches=[prefix+[(41,b"DATA,B41-F1-")],[(62,b"[SYSTEM] Gateway ready\n")]+[
        (62+2*i,f"DATA,{R},{i if reboot else i+20},66.0,54.0,-1,1850\n".encode())
        for i in range(1,11)]]
    script=Script(batches)
    with Lab("legacy") as lab:
        rt=lab.rt
        for x in serial_inputs(replace(rt.cfg,retries=1),"IN_MEMORY_ONLY",SRC,(R,),opener=script,
                               clock=script.clock,delay=0):
            rt.process(x)
        counts=rt.counts
        assert script.opens==2 and counts["malformed"]==1 and counts["disconnect"]==2
        assert counts["ignored_temporal"]==(10 if reboot else 0)
        assert counts["open"]==(0 if reboot else 1)
        return dict(processed=counts["processed"],ignored=counts["ignored_temporal"],
                    active=rt.health()["active"],disconnects=counts["disconnect"],
                    truncated=counts["malformed"],diagnostics=counts["diagnostic"])


def framing():
    cuts=partial=0
    for r in ROOMS:
        line=gateway(wire(r,3,1,66),r)
        for split in range(1,len(line)):
            decoder=Framer()
            assert not list(decoder.feed(line[:split]))
            complete,=decoder.feed(line[split:])
            e,x=parse((complete+"\n").encode(),1)
            assert e==3 and x.event.reading.room==r
            cuts+=1
            decoder=Framer()
            assert not list(decoder.feed(line[:split]))
            error,=decoder.finish()
            assert error.reason=="truncated"
            restored,=decoder.feed(line)
            assert restored==complete
            partial+=1
    with Lab() as lab:
        for i in range(1,21):
            for r in ROOMS:
                assert lab.send(*parse(gateway(wire(r,2,i),r),2*i))
        for r in ROOMS:
            lab.tick(r,62)
        for j,r in enumerate(ROOMS):
            # Gateway reboot only, both reboot, and first delivered after prefix loss.
            e,q=((2,21),(3,1),(3,7))[j]
            packet=wire(r,e,q,66)
            assert lab.send(*parse(gateway(packet,r),64))[0].severity=="CRITICAL"
            assert lab.send(*parse(gateway(packet,r),66)) is None
        assert lab.rt.health()["active"]==3
    return dict(byte_splits=cuts,truncated_then_recovered=partial,
                simultaneous_critical=3,duplicates_rejected=3)


if __name__=="__main__":
    env=start()
    logging.disable(logging.CRITICAL)
    finish(env,"link.json",dict(gateway_only=legacy(False),joint_reset=legacy(True),
                                candidate=framing()))
