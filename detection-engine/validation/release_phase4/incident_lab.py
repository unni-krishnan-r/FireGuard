"""Hidden generation changes around each recovery decision, with independent timing oracle."""
from collections import Counter
from pathlib import Path
import random
import tempfile
from study import KEYS, R, ROOMS, SRC, RestartRuntime, config, finish, item, reply, send, tick, wire
from detection_engine.monitor import Monitor
from detection_engine.fusion import Severity
from detection_engine.proof import Gate, decode_frame
from detection_engine.settings import Settings, Polarity
from scenarios import sweep
from boundary import run as original

SETTINGS=Settings(capacity=3,polarity=Polarity.FALLING)

def decode(raw):
    return decode_frame("DATA3,"+raw.hex(),SRC,KEYS)


def trial(seed):
    rng=random.Random(seed)
    tally=Counter()
    examples={}
    for i in range(60000):
        # q5 is the 4th eligible normal, q6 corroborates, q7 retires the old link.
        q=5 if i<50000 else 6+i%2
        room=ROOMS[i%3]
        epoch=i+1
        now=2*q
        sent=rng.randint(1,400)
        changed=sent+rng.randint(1,400)
        received=changed+rng.randint(1,500)
        visible=i%7==0
        # Independent trial initial state after an active critical and 3 clean observations.
        mon=Monitor(SETTINGS)
        state=mon._room(SRC,room,2)
        state.severity=Severity.CRITICAL
        ident=state.incident=f"{epoch:024x}"
        state.clear_count=3
        state.last=state.clock=8.
        gate=Gate(KEYS,session=epoch)
        for j in range(5,q):
            prepared=decode(wire(epoch,j,room,g=310+j))
            ask=gate.receive(prepared,j*2)
            assert gate.receive(decode(reply(ask.request,prepared.raw)),j*2+.02).kind=="verified"
            mon.observe(prepared.event,j*2+.02,verified_order=("next",0),requested_at=j*2)
        frame=decode(wire(epoch,q,room,g=310+q))
        ask=gate.receive(frame,now)
        late=decode(reply(ask.request,frame.raw))
        other=decode(wire(epoch+1,1,room,t=66))
        if visible:
            started=now+changed/1000
            req=gate.receive(other,started)
            state.break_run()
        response=gate.receive(late,now+received/1000)
        assert (response.kind=="verified")== (not visible and received<=1000)
        if response.kind=="verified":
            snap=mon.observe(frame.event,now+received/1000,verified_order=("next",0),requested_at=now)
            if q==5:
                assert snap.incident_id==ident and state.recovery.candidate is not None
            if q==6:
                assert snap.incident_id is None and state.recovery.link[0]==ident
            if q==7:
                assert not state.recovery.link
            category=f"q{q}_hidden_timely"
            examples.setdefault(category,dict(seed=seed,index=i,sign_ms=sent,reset_ms=changed,
                                                receipt_ms=received,closed=snap.incident_id is None))
        elif visible:
            category=f"q{q}_visible"
        else:
            category=f"q{q}_late_rejected"
            state.break_run()
        if not visible:
            started=now+received/1000+.03
            req=gate.receive(other,started)
        end=now+received/1000+.05
        if end-started>1:
            assert gate.receive(decode(reply(req.request,other.raw)),end).kind=="expired"
            req=gate.receive(other,end+.1)
            started=end+.1
            end+=.12
        fresh=decode(reply(req.request,other.raw))
        assert gate.receive(fresh,end).kind=="verified"
        result=mon.observe(other.event,end,verified_order=("verified_restart",0),requested_at=started)
        assert result.severity=="CRITICAL"
        assert (result.incident_id==ident)==(q!=7 or response.kind!="verified")
        assert gate.receive(fresh,end+.01).kind=="unmatched_proof"
        tally[category]+=1
        tally["trials"]+=1
        tally["new_after_retirement"]+=result.incident_id!=ident
        tally["critical_confirmed"]+=1
        tally["guarded_historical_close"]+=category=="q6_hidden_timely"
        tally["q5_split"]+=q==5 and result.incident_id!=ident
    return dict(counts=tally,examples=examples)


def concurrent(tmp):
    cfg=config(tmp/"three")
    rng=random.Random(410403)
    ids={}
    counts=Counter()
    for block in range(32):
        with RestartRuntime(cfg,KEYS) as rt:
            for k in range(32):
                e=block*32+k+1
                start=4.*e
                packets={r:wire(e,1,r,t=66+rng.random(),g=310+k) for r in ROOMS}
                for r in rng.sample(ROOMS,3):
                    rt.process(item(packets[r],start))
                responses=list(rt.requests())
                assert len(responses)==3
                rng.shuffle(responses)
                for ask in responses:
                    room=bytes.fromhex(ask[5:].decode())[4:20].rstrip(b"\0").decode()
                    proof=reply(ask,packets[room])
                    s=rt.process(item(proof,start+rng.uniform(.01,.99)))[0]
                    assert s.severity=="CRITICAL" and ids.setdefault(room,s.incident_id)==s.incident_id
                    assert rt.process(item(proof,start+1)) is None
                    counts["accepted"]+=1
                    counts["duplicate_refused"]+=1
                assert len(set(ids.values()))==3
                counts["simultaneous"]+=e>1
            counts["opens"]+=rt.counts["open"]
            counts["reopens"]+=block>0
    assert counts["opens"]==3
    return counts


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg4-sweep-") as tmp:
        p=Path(tmp)
        witness={k:original(p,k) for k in ("control","visible","hidden")}
        assert not witness["hidden"]["closed"] and witness["hidden"]["later_same_incident"]
        finish("incident",dict(original_witness=witness,
               timing={s:trial(s) for s in (410401,410402)},
               simultaneous=concurrent(p),full=sweep(p,0),first_lost=sweep(p,1)))
