"""Enumerate six post-prefix decisions against an independent timed incident oracle."""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from study import R, SRC, finish
from incident_lab import SETTINGS
from detection_engine.contract import Values, validate
from detection_engine.fusion import Severity
from detection_engine.monitor import Monitor

ALPHABET=dict(n="clean",f="rapid clean",b="boundary clean",h="critical",
              i="invalid",r="generation change",g="sequence gap",a="review hold")
EVENTS={(q,k):validate(Values(R,q,66. if k=="h" else 26.,104. if k=="i" else 53.,
                               310+q,1850+q),SRC,datetime(2026,1,1,tzinfo=UTC))
        for q in range(5,11) for k in ALPHABET}
counts=Counter()


def explore(prior,path,mode,run,mark):
    if len(path)==6:
        counts["leaves"]+=1
        return
    q=len(path)+5
    for k in ALPHABET:
        # Clocks in quarter-second ticks. Challenge issued one tick before receipt.
        room=deepcopy(prior,{id(SETTINGS):SETTINGS})
        mon=Monitor(SETTINGS)
        mon.rooms[SRC,R]=room
        now=round(room.clock*4)+dict(f=2,b=5).get(k,8)
        order={"r":("verified_restart",0),"g":("gap",1)}.get(k,("next",0))
        before=room.incident
        s=mon.observe(EVENTS[q,k],now/4,verified_order=order,
                      requested_at=(now-1)/4,review_hold=k=="a")
        act=s.transition.action if s.transition else None
        clean=k in "nfb"
        m,n,t=mode,run,mark
        if mode=="active":
            n=min(4,run+1) if clean else 0
            if n<4:
                t=None
            elif mark is None:
                t=now
            elif now-mark>5:
                m,n,t="guard",0,now
                counts["closures"]+=1
            assert (act=="close")==(m=="guard"),path+k
            assert (s.transition.incident_id if m=="guard" else s.incident_id)==before,path+k
        elif mode=="guard":
            if not clean:
                m,t="active",None
                counts["continuations"]+=1
                assert s.incident_id==prior.recovery.link[0] and act=="escalate",path+k
            elif now-mark>5:
                m,t="retired",None
                counts["retirements"]+=1
        elif k=="h":
            m="active"
            assert act=="open",path+k
            counts["new_hazards"]+=1
        assert (act=="open")==bool(mode=="retired" and k=="h"),path+k
        assert (s.severity=="CRITICAL")==bool(m=="active")==bool(room.incident),path+k
        assert bool(room.recovery.link)==(m=="guard"),path+k
        assert (room.recovery.candidate is not None)==(m=="active" and n==4),path+k
        assert room.clear_count==n,path+k
        counts["prefixes"]+=1
        explore(room,path+k,m,n,t)


if __name__=="__main__":
    state=Monitor(SETTINGS)._room(SRC,R,2.)
    state.severity=Severity.CRITICAL
    state.last=state.clock=8.
    state.clear_count=3
    state.incident="a"*24
    explore(state,"","active",3,None)
    assert counts["leaves"]==8**6
    finish("state",dict(alphabet=ALPHABET,depth=6,counts=counts,mismatches=0))
