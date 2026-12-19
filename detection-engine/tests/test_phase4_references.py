"""Reference provenance and containment. All state is synthetic and disposable."""
from dataclasses import replace
import json
import sqlite3

import pytest

from detection_engine import references
from detection_engine.delivery import encode
from detection_engine.settings import Polarity
from test_restart import KEYS, R, ROOMS, SRC, RestartRuntime, config, item, send, tick, wire


def normal(q, room=R, epoch=1):
    return wire(epoch, q, room, t=26+(q % 5-2)/6, g=312+q%11, h=53+q%3, o=1850+q%19)


def warm(rt, n=30, room=R):
    for i in range(1, n+1):
        send(rt, normal(i, room), 2*i)
    return rt.monitor.rooms[SRC,room].baseline


def suffix(rt, epoch, offset=0):
    for i in range(31,36):
        snap = send(rt, wire(epoch, i if epoch==1 else i-30, t=33, g=570,
                             h=53+i%3, o=1850+i%19), 2*i+offset)
        assert not snap.learned
    return snap


@pytest.mark.parametrize("reopen,node",[(True,False),(False,True),(True,True)])
def test_warning_survives_receiver_or_node_restart(tmp_path,reopen,node):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        base=warm(rt)
        assert base.ready
        expected=base.reference.copy()
        samples=list(base.samples)
        if not reopen:
            assert suffix(rt,2).severity=="WARNING"
            assert list(base.samples)==samples
    with RestartRuntime(cfg,KEYS) as rt:
        restored=rt.monitor.rooms[SRC,R].baseline
        assert restored.reference==expected and list(restored.samples)==samples
        assert rt.store.reference_state[R]=="restored"
        if reopen:
            assert suffix(rt,2 if node else 1).severity=="WARNING"
            assert restored.reference==expected


def test_partial_pre_restart_training_cannot_accumulate(tmp_path):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        assert not warm(rt,8).ready
        send(rt,normal(1,epoch=2),20)
        assert not rt.monitor.rooms[SRC,R].baseline.samples
        send(rt,normal(2,epoch=2),22)
    with RestartRuntime(cfg,KEYS) as rt:
        assert not rt.monitor.rooms[SRC,R].baseline.samples


@pytest.mark.parametrize("fault",["deleted","tamper","wrong_room","older_head","oversize",
                                  "unknown_format","wrong_shape","bad_values","bad_timestamp","fake_seq"])
def test_damaged_history_quarantines_only_affected_room(tmp_path,fault):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        warm(rt,20)
        warm(rt,20,ROOMS[1])
        db=rt.store.db
        original=db.execute("SELECT body,seal FROM learned_refs WHERE room=?",(R,)).fetchone()
        inc=send(rt,wire(1,21,t=66),42).incident_id
        assert inc
        body,seal=db.execute("SELECT body,seal FROM learned_refs WHERE room=?",(R,)).fetchone()
        if fault=="older_head":
            body,seal=original
        elif fault=="tamper":
            body+=" "
        elif fault=="wrong_room":
            body,seal=db.execute("SELECT body,seal FROM learned_refs WHERE room=?",(ROOMS[1],)).fetchone()
        elif fault=="oversize":
            body="x"*50000
        elif fault!="deleted":
            # A buggy earlier encoder may authentically persist an incompatible record.
            d=json.loads(body)
            if fault=="unknown_format":
                d["v"]+=1
            elif fault=="bad_values":
                d["samples"][-1][-1]=0.0
            elif fault=="bad_timestamp":
                d["samples"][-1][0]=d["samples"][-2][0]
            elif fault=="fake_seq":
                d["samples"][-1][3]=1000
            elif fault=="wrong_shape":
                d["samples"][-1].pop()
            body=encode(d)
            seal=references._seal(rt.store,R,rt.gate.heads[R],body)
        with db:
            if fault=="deleted":
                db.execute("DELETE FROM learned_refs WHERE room=?",(R,))
            else:
                db.execute("UPDATE learned_refs SET body=?,seal=? WHERE room=?",(body,seal,R))
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.store.reference_state[R]=="invalid"
        assert rt.store.reference_state[ROOMS[1]]=="restored"
        for q in range(22,50):
            snap=send(rt,normal(q),2*q)
            assert snap.incident_id==inc and not snap.learned and not snap.baseline_ready
        assert send(rt,wire(1,50,t=66),100).severity=="CRITICAL"
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.store.reference_state[R]=="invalid"
        assert rt.monitor.rooms[SRC,R].incident==inc


@pytest.mark.parametrize("kind",["wall","elapsed","rollback"])
def test_age_guard_blocks_hazard_relearning_then_recovers(tmp_path,kind,monkeypatch):
    cfg=config(tmp_path/"history")
    clock=[1800000000000]
    monkeypatch.setattr(references,"_wall_ms",lambda:clock[0])
    with RestartRuntime(cfg,KEYS) as rt:
        assert warm(rt).ready
    advance=references.MAX_AGE_S+1
    if kind=="rollback":
        clock[0]-=5000
    if kind=="wall":
        clock[0]+=advance*1000
    offset=advance if kind=="elapsed" else 0
    label="clock_rollback" if kind=="rollback" else "expired"
    with RestartRuntime(cfg,KEYS) as rt:
        snap=suffix(rt,2,offset)
        assert not snap.baseline_ready and snap.severity!="NORMAL"
        assert rt.store.reference_state[R]==label
    with RestartRuntime(cfg,KEYS) as rt:
        for q in range(6,30):
            s=send(rt,wire(2,q,t=33,g=570,h=53+q%3,o=1850+q%19),60+q*2+offset)
            assert not s.learned and s.severity!="NORMAL"
        if kind=="rollback":
            assert not send(rt,normal(30,epoch=2),120).learned
            clock[0]+=5000
        for q in range(31,61):
            snap=send(rt,normal(q,epoch=2),60+q*2+offset)
        assert snap.baseline_ready and rt.store.reference_state[R]=="ready"


def test_review_hold_and_sensor_faults_never_enter_reference(tmp_path):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        expected=list(warm(rt).samples)
        for i,bad in enumerate((dict(g=-1),dict(t=float("nan")),dict(h=101),dict(o=-1)),31):
            assert not send(rt,wire(1,i,**bad),2*i).learned
        rt.process(item(wire(1,35,t=66),70))
        rt.requests()
        tick(rt,72)
        for i in range(36,42):
            assert not send(rt,normal(i),2*i+1).learned
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.store.unresolved(R)==1
        assert list(rt.monitor.rooms[SRC,R].baseline.samples)==expected


def test_reference_and_verified_cursor_commit_atomically(tmp_path):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        model=warm(rt)
        before=list(model.samples)
        rt.store.db.execute("CREATE TEMP TRIGGER fail_learn BEFORE INSERT ON learned_refs "
                            "BEGIN SELECT RAISE(ABORT,'forced'); END")
        with pytest.raises(sqlite3.Error):
            send(rt,normal(31),62)
        assert rt.failed
    with RestartRuntime(cfg,KEYS) as rt:
        assert rt.gate.heads[R].seq==30 and list(rt.monitor.rooms[SRC,R].baseline.samples)==before
        send(rt,normal(31),62)
        assert rt.gate.heads[R].seq==31


def test_no_reference_transfer_across_configuration_or_key(tmp_path):
    cfg=config(tmp_path/"history")
    with RestartRuntime(cfg,KEYS) as rt:
        assert warm(rt).ready
    with pytest.raises(ValueError):
        RestartRuntime(replace(cfg,settings=replace(cfg.settings,polarity=Polarity.RISING)),KEYS)
    with pytest.raises(ValueError):
        RestartRuntime(cfg,dict(KEYS,**{R:b"x"*32}))
