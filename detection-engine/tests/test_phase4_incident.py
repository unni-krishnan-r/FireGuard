"""FG3 barrier, guard and persistence regressions using only public synthetic frames."""
from dataclasses import replace
import pytest

from detection_engine.delivery import encode, fingerprint
from test_restart import KEYS, SRC, R, config, item, reply, send, tick, wire, RestartRuntime


def prefix(rt, stop=4):
    incident=send(rt,wire(1,1,t=66),2).incident_id
    for q in range(2,stop+1):
        s=send(rt,wire(1,q,g=310+q),2*q)
        if q<=5:
            assert s.incident_id==incident
    return incident


@pytest.mark.parametrize("q",[5,6,7])
@pytest.mark.parametrize("reopen",[False,True])
def test_recovery_frontier(tmp_path,q,reopen):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        inc=prefix(rt,q-1)
        d=wire(1,q,g=310+q)
        rt.process(item(d,q*2))
        proof=reply(rt.requests()[0],d)
        # Physical change at +200 ms is hidden until after the delayed proof.
        s=rt.process(item(proof,q*2+.50))[0]
        health=rt.health()["freshness"][R]
        if q==5:
            assert s.incident_id==inc and health["recovery"]=="provisional"
        elif q==6:
            assert s.transition.action=="close" and health["guarded_incident"]==inc
            assert health["guarded_peak"]=="CRITICAL" and rt.health()["coverage_degraded"]
        else:
            assert health["recovery"]=="none"
        if not reopen:
            result=send(rt,wire(2,1,t=66),q*2+.60)
    if reopen:
        with RestartRuntime(cfg,KEYS) as rt:
            if q==5:
                assert rt.health()["freshness"][R]["recovery"]=="requalifying"
            result=send(rt,wire(2,1,t=66),q*2+.60)
    assert (result.incident_id==inc)==(q<=6)
    assert result.severity=="CRITICAL"
    if q==6:
        assert "INCIDENT_CONTINUED" in result.reasons and result.transition.action=="escalate"


@pytest.mark.parametrize("disturbance",["deadline","restart","gap","invalid","missing","clock","review"])
def test_corroboration_requires_clean_successor(tmp_path,disturbance):
    cfg=config(tmp_path/"x")
    with RestartRuntime(cfg,KEYS) as rt:
        inc=prefix(rt,5)
        if disturbance=="review":
            rt.process(item(wire(1,6,t=66),12))
            rt.requests()
            tick(rt,14)
            d=wire(1,7)
        elif disturbance=="restart":
            d=wire(2,1)
        elif disturbance=="clock":
            rt.process(item(wire(1,6),9))
            d=wire(1,6)
        elif disturbance=="invalid":
            d=wire(1,6,h=102)
        elif disturbance=="missing":
            d=wire(1,6,g=-1)
        elif disturbance=="gap":
            d=wire(1,7)
        else:
            d=wire(1,6)
        s=send(rt,d,11.0 if disturbance=="deadline" else 14.1)
        assert s.incident_id==inc and s.severity=="CRITICAL"
        assert rt.counts["close"]==0


def test_restart_requires_fresh_qualification(tmp_path):
    cfg=config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        inc=prefix(rt,5)
    with RestartRuntime(cfg,KEYS) as rt:
        for q in range(6,10):
            assert send(rt,wire(1,q,g=q+310),q*2).incident_id==inc
        assert send(rt,wire(1,10),20).transition.action=="close"
        assert send(rt,wire(1,11),22).incident_id is None
        assert rt.health()["guarded"]==0


@pytest.mark.parametrize("damage",["DELETE FROM recovery","UPDATE recovery SET body='[null,null]'",
        "DELETE FROM audit_seal","DELETE FROM evidence_seals","DELETE FROM evidence"])
def test_lost_guard_or_holds_stop_startup(tmp_path,damage):
    cfg=config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        prefix(rt,5)
        with rt.store.db:
            rt.store.db.execute(damage)
    with pytest.raises(ValueError):
        RestartRuntime(cfg,KEYS)


def test_recomputed_plain_checksum_does_not_release_hold(tmp_path):
    cfg=config(tmp_path/"x")
    with RestartRuntime(cfg,KEYS) as rt:
        rt.process(item(wire(1,1,t=66),1))
        db=rt.store.db
        record=list(db.execute("SELECT * FROM evidence").fetchone())
        record[8]=0
        with db:
            db.execute("UPDATE evidence SET unresolved=0, checksum=?",(fingerprint(encode(record[:-1])),))
    with pytest.raises(ValueError,match="evidence seal"):
        RestartRuntime(cfg,KEYS)


def test_protected_telemetry_bound_to_checkpoint(tmp_path):
    cfg=replace(config(tmp_path/"s"),telemetry_every=30,protect_telemetry=True)
    with RestartRuntime(cfg,KEYS) as rt:
        send(rt,wire(1,1,t=66),1)
        assert rt.store.db.execute("SELECT count(*) FROM pending WHERE priority=1").fetchone()==(1,)
    with pytest.raises(ValueError):
        RestartRuntime(replace(cfg,protect_telemetry=False), KEYS)
