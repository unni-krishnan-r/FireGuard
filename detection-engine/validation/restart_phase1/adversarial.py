"""Deterministic boundaries and counterexamples. Assertions document observed limitations too."""
from collections import Counter
from dataclasses import replace
from itertools import product
import logging
from math import nan
from time import perf_counter_ns

from lab import (Lab, MOD, MAX_E, Lease, R, ROOMS, SRC, WIRE, decision, finish, gateway,
                 parse, sample, start, wire)
from detection_engine.stream import decode


def rejects(f):
    try:
        f()
    except (ValueError,OverflowError):
        return 1
    raise AssertionError("expected refusal")


def protocol():
    valid=wire(R,MAX_E,MOD-1,66,46,-1,4095,MOD-1)
    line=gateway(valid,R)
    e,x=parse(line,12)
    assert (e,x.event.reading.seq)==(MAX_E,MOD-1)
    assert x.event.reading.temperature_c.value==66 and x.event.reading.mq2_adc.value is None
    bad=[valid[:i] for i in range(52)] + [valid+b"0",b"X"+valid[1:],
        valid[:2]+b"\x03"+valid[3:],valid[:3]+b"\x01"+valid[4:],
        valid[:18]+b"\x01"+valid[19:],wire(R,0,1),wire(R,1,0)]
    radio=sum(rejects(lambda:gateway(data,R)) for data in bad)
    radio+=rejects(lambda:gateway(valid,ROOMS[1]))
    lines=[b"DATA,"+line[6:],line[:-1],line+b"\n",line+b"x"*260,line.replace(b"66.0",b"66"),
           b"\xff"+line[1:],line.replace(R.encode(),b"B1-F2-R4")]
    for v in (b"-1",b"0",b"01",b"1.0",b"18446744073709551616",b"+1",b"9"*38):
        lines.append(line.replace(str(MAX_E).encode(),v))
    for v in (b"-1",b"4294967296",b"01"):
        lines.append(line.replace(b"4294967295",v))
    serial=sum(rejects(lambda:parse(data,1)) for data in lines)
    old=b"DATA,B41-F1-R1,1,66.0,51.0,-1,1850\n"
    assert next(decode(SRC,[old])).kind=="accepted"
    assert next(decode(SRC,[line])).kind=="malformed"
    # The gateway is stateless. A duplicate across a gateway restart remains a duplicate.
    with Lab() as rt:
        assert rt.send(*parse(gateway(valid,R),1))[0].severity=="CRITICAL"
        assert rt.send(*parse(gateway(valid,R),2)) is None
        assert rt.send(*parse(gateway(wire(R,MAX_E,1,66),R),3)) is None
    # A syntactically valid modified temperature is NOT detected by this codec.
    changed=wire(R,MAX_E,MOD-1,24,46,-1,4095,MOD-1)
    assert parse(gateway(changed,R),3)[1].event.reading.temperature_c.value==24
    return dict(radio_refused=radio,line_refused=serial,bytes=WIRE.size,
        example_line_bytes=len(line),legacy_line_bytes=len(old),legacy_accepts_legacy=True,
        legacy_refuses_new=True,integrity_provided_by_codec=False)


def active():
    # Preserve a single incident through multiple resets and a long outage.
    with Lab(hybrid=True) as rt:
        for i in range(1,26):
            for room in ROOMS:
                rt.send(1,sample(i,2*i,room,g=310+i%11))
        assert all(s.baseline.ready for s in rt.rt.monitor.rooms.values())
        for i in range(26,29):
            for room in ROOMS:
                rt.send(1,sample(i,2*i,room,t=47,g=1150))
        ids={r:rt.rt.monitor.rooms[SRC,r].incident for r in ROOMS}
        assert None not in ids.values() and len(set(ids.values()))==3
        assert all(s.severity=="WARNING" for s in rt.rt.monitor.rooms.values())
        for epoch in range(2,14):
            for r in ROOMS:
                s,_=rt.send(epoch,sample(1,56+2*epoch,r,t=66 if epoch==2 else 26))
                assert s.severity=="CRITICAL" and s.incident_id==ids[r]
                assert not s.baseline_ready and not s.learned
                assert not rt.rt.monitor.rooms[SRC,r].baseline.samples
                assert all(x.count<=1 for x in s.features.values())
                assert rt.rt.advisor.streaks[SRC,r]==0
        for room in ROOMS:
            assert rt.tick(room,100)[0].health=="OFFLINE"
            assert rt.send(12,sample(99,101,room,t=66)) is None
            assert rt.rt.monitor.rooms[SRC,room].incident==ids[room]
        # MQ-2 unavailable until the first scheduled sample at 600 s of this boot.
        for i in range(11,304):
            for room in ROOMS:
                s,_=rt.send(13,sample(i,80+2*i,room,g=-1 if i<300 else 310+i%11))
                if i<303:
                    assert s.incident_id==ids[room]
                else:
                    assert not s.incident_id and s.transition.action=="close"
                    assert s.transition.incident_id==ids[room]
        counts=rt.rt.counts
        assert counts["open"]==counts["close"]==counts["escalate"]==3
        return dict(rooms=3,consecutive_resets=12,open=counts["open"],escalate=counts["escalate"],
                    close=counts["close"],closure_boot_seq=303,closure_s=606,
                    model_fallbacks=rt.rt.advisor.failures)


def baseline():
    # Same samples, continuous state vs genuine new generation.
    with Lab() as normal,Lab() as reset:
        for i in range(1,31):
            for rt in (normal,reset):
                rt.send(1,sample(i,2*i,g=310+i%11))
        for j in range(1,6):
            a=normal.send(1,sample(j+30,60+2*j,t=33,g=570,h=54,o=1850))[0]
            b=reset.send(2,sample(j,60+2*j,t=33,g=570,h=54,o=1850))[0]
        assert a.severity=="WARNING" and b.severity=="UNKNOWN"
    with Lab() as clean:
        for i in range(1,26):
            clean.send(1,sample(i,i*2,g=312+i%11))
        first_normal=None
        for i in range(1,325):
            x=clean.send(2,sample(i,50+2*i,g=-1 if i<300 else 312+i%11))[0]
            assert x.incident_id is None
            if x.severity=="NORMAL" and first_normal is None:
                first_normal=i
        assert first_normal==316
    return dict(continuous=a.severity,reset_same_suffix=b.severity,
                first_normal_boot_seq=first_normal,first_normal_s=first_normal*2)


def malformed_and_clock():
    with Lab() as rt:
        rt.send(1,sample(65,1))
        assert rt.send(2,sample(1,1,t=66)) is None and rt.heads[R]==(1,65)
        assert rt.send(2,sample(1,.5,t=66)) is None
        assert rt.send(2,sample(1,2,t=66,h=105))[0].severity=="CRITICAL"
        assert rt.heads[R]==(2,1)
        assert rt.send(2,sample(1,3,t=66,h=105)) is None
        assert rt.send(2,sample(1,4)) is None
        assert rt.send(3,sample(2,5,t=nan,h=nan,o=-1))[0].severity=="CRITICAL"
        assert rt.send(3,sample(3,6,t=nan,h=nan,g=2300))[0].severity=="CRITICAL"
        assert rt.send(3,sample(4,7,"B1-F1-R9",t=66)) is None
        assert rt.send(3,replace(sample(4,7),source=replace(SRC,name="other"))) is None
    with Lab() as rt:
        rt.send(1,sample(9,5))
        blank=rt.send(2,sample(1,6,t=nan,h=nan,o=-1))[0]
        assert blank.health=="DEGRADED" and blank.severity=="UNKNOWN"
        assert rt.send(2,sample(2,7,t=nan,h=nan,g=2200))[0].severity=="CRITICAL"
    with Lab() as rt:
        rt.send(1,sample(2,1))
        assert rt.send(2,sample(1,2,h=104))[0].severity=="UNKNOWN"
        assert rt.send(2,sample(1,3,t=66)) is None  # changed body at immutable coordinate
        assert rt.send(2,sample(2,4,t=66))[0].severity=="CRITICAL"
    return dict(equal_or_reversed_time_rejected=2,invalid_sibling_critical=True,
                all_missing="degraded",same_coordinate_corrected_body_ignored=True)


def delayed():
    with Lab() as rt:
        rt.send(4,sample(55,1))
        prior=rt.send(4,sample(56,2,t=66))
        assert prior  # may be delivered after real boot but before any new frame
        assert rt.send(5,sample(3,3))
        assert rt.send(4,sample(57,4,t=66)) is None
        assert rt.send(5,sample(3,5)) is None
        assert rt.send(5,sample(1,6,t=66)) is None
    with Lab() as rt:
        rt.send(1,sample(60,1))
        rt.send(2,sample(2,2))
        late=rt.send(2,sample(1,3,t=66))
        assert late is None and rt.rt.health()["active"]==0
    with Lab("legacy") as rt:
        for q in range(1,81):
            rt.send(1,sample(q,q*2))
        assert rt.send(1,sample(1,162,t=66))[0].severity=="CRITICAL"
    # Even a real reboot is ambiguous to a legacy receiver with an identical byte trace.
    with Lab("legacy") as rt:
        rt.send(1,sample(1,1))
        assert rt.send(2,sample(1,3,t=66)) is None
    return dict(old_ahead_accepted_before_new_epoch=True,old_rejected_after_epoch=True,
                lone_critical_arriving_behind_newer_normal_missed=True,
                legacy_old_one_reopened_after_80=True)


def rollover():
    t0=0
    with Lab("legacy") as rt:
        states=[]
        for q in (MOD-2,MOD-1,0,1):
            t0+=2
            snap=rt.send(1,sample(q,t0))[0]
            states.append(next((r for r in snap.reasons if r.startswith("ROLLOVER")),"accepted"))
        assert states[2]=="ROLLOVER"
        assert rt.send(1,sample(MOD-1,t0+2,t=66)) is None
    with Lab("legacy") as rt:
        rt.send(1,sample(MOD-1,1))
        snap=rt.send(2,sample(1,2,t=66))[0]
        assert "ROLLOVER_GAP" in snap.reasons and "POSSIBLE_RESTART" not in snap.reasons
    with Lab() as rt:
        for n,(generation,seq,uptime) in enumerate(((17,MOD-2,MOD-1),(17,MOD-1,4),(18,1,6)),1):
            out=rt.send(*parse(gateway(wire(R,generation,seq,66,ms=uptime),R),n))
            assert out[0].severity=="CRITICAL"
        assert rt.send(17,sample(MOD-1,4)) is None
        assert rt.send(18,sample(0,5)) is None
        assert rt.send(18,sample(MOD//2+3,6)) is not None
        assert rt.send(MAX_E+1,sample(1,7)) is None
    return dict(legacy_wrap=states,legacy_reboot_near_wrap="rollover_gap",
                ordered_rotation=True,uptime_wrap_ok=True,no_same_generation_zero=True)


def handshake():
    with Lab("lease") as rt:
        assert rt.grant(R)==1
        assert rt.send(1,sample(1,1))
        l=rt.leases[R]
        a=l.challenge()
        b=l.challenge()
        assert not l.confirm(a,True) and not l.confirm(b,False)
        assert rt.send(a,sample(1,2,t=66)) is None
        assert rt.send(b,sample(1,3,t=66)) is None
        assert l.confirm(b,True) and not l.confirm(b,True)
        assert rt.send(b,sample(2,4,t=66))[0].severity=="CRITICAL"
        # Gateway reset with durable last issued ordinal; no silent reactivation.
        rt.leases[R]=Lease(l.issued)
        assert rt.send(b,sample(3,5)) is None
        assert rt.grant(R)==4
        assert rt.send(4,sample(1,6))[0].severity=="CRITICAL"
    rejects(Lease(MAX_E).challenge)
    waits=[]
    for delay in (0,1,2,5,10,15):
        with Lab("lease") as rt:
            token=rt.leases[R].challenge()
            first=None
            for n in range(1,17):
                if n==delay+1:
                    assert rt.leases[R].confirm(token,True)
                answer=rt.send(token,sample(n,2*n,t=66 if n<=10 else 26))
                if answer and answer[0].severity=="CRITICAL" and first is None:
                    first=2*(n-1)
            waits.append(dict(unconfirmed_samples=delay,detect_after_s=first))
    return dict(unbuffered_handshake=waits,stale_confirmation_rejected=True,
                gateway_regrant=True)


def allocation():
    # Abstract atomic old-or-new durable word. Only confirmed reservation permits use.
    runs=transmissions=0
    for pattern in product(("abort","committed_no_ack","ok"),repeat=8):
        durable=last=0
        for outcome in pattern:
            candidate=durable+1
            if outcome!="abort":
                durable=candidate
            if outcome=="ok":
                assert durable>last
                last=durable
                transmissions+=1
        runs+=1
    # Ambiguous reset of durable state and unknown boot tokens, not hostile traffic.
    assert decision((8,20),7,1)=="retired"
    assert decision((8,20),8,21)=="forward"
    # First-observed token B after A,C is not proof of a new boot.
    accepted=[]
    seen=set()
    for token in ("A","C","B","A"):
        if token not in seen:
            accepted.append(token)
            seen.add(token)
    assert accepted==["A","C","B"]
    return dict(cut_patterns=runs,confirmed_first_sends=transmissions,reused_under_atomic_model=0,
                delayed_unseen_token_accepted=accepted[-1],same_generation_reuse_can_advance=True)


def no_restart_parity():
    n=0
    times={"legacy":[],"ordered":[]}
    with Lab("legacy",hybrid=True) as a,Lab(hybrid=True) as b:
        for seq in range(1,1501):
            for k,room in enumerate(ROOMS):
                if seq%101 in (6,7,8,9):
                    assert a.tick(room,seq*2)==b.tick(room,seq*2)
                    continue
                critical=(seq+3*k)%130 in range(60,64)
                x=sample(seq,2*seq,room,t=66 if critical else None,g=300+seq%11)
                order=(a,b) if seq%2 else (b,a)
                answers=[]
                for rt in order:
                    t=perf_counter_ns()
                    pair=rt.send(1,x)
                    times[rt.policy].append((perf_counter_ns()-t)/1000)
                    answers.append(pair)
                assert answers[0]==answers[1]
                n+=1
        assert not a.rt.advisor.failures and not b.rt.advisor.failures
    def timing(xs):
        data=sorted(xs)
        return {str(p):round(data[int((len(data)-1)*p/100)],3) for p in (50,95,99)}
    return dict(equal_snapshots_and_advice=n,ticks=4500-n,send_us={k:timing(v) for k,v in times.items()})


if __name__=="__main__":
    env=start()
    logging.disable(logging.CRITICAL)
    results={}
    for test in (protocol,active,baseline,malformed_and_clock,delayed,rollover,handshake,
                 allocation,no_restart_parity):
        results[test.__name__]=test()
        print("checked",test.__name__,flush=True)
    finish(env,"adversarial.json",dict(probes=results))
