"""Bounded local experiments. No hardware, cloud SDK clients or pre-existing databases."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event
import time
from types import SimpleNamespace
from unittest.mock import patch

from common import MODEL, PIN, ROOMS, finish, start, summary
from bench import BIND, SRC, config, item
from detection_engine import quota
from detection_engine.advisory import load
from detection_engine.delivery import Ack, MockBackend
from detection_engine.runtime import Runtime, Input
from detection_engine.runtime_status import snapshot
from detection_engine.settings import Settings
from detection_engine.stream import decode

R = ROOMS[0]


def rejects(cls,f):
    try:
        f()
    except cls:
        return True
    raise AssertionError("Expected rejection")


def keys(rt):
    return dict(rt.store.db.execute("SELECT id,checksum FROM pending"))


def crash(path,phase):
    """In a disposable child, exit between local atomic group, promotion and ACK."""
    rt = Runtime(config(path,limit=4))
    if phase == "staged":
        original = rt.store._stage
        def after_insert(messages):
            original(messages)
            assert rt.store.db.in_transaction
            os._exit(71)
        rt.store._stage = after_insert
    elif phase == "committed":
        rt.store.promote = lambda: os._exit(72)
    rt.process(item(R,9,16,67))
    if phase == "received":
        row=rt.store.next_delivery(time.time())
        msg=json.loads(row[1])
        # Persist a test-only receipt outside the sender before the ACK returns.
        with (path.parent/"receipt.json").open("x") as f:
            json.dump(msg,f)
            f.flush()
            os.fsync(f.fileno())
        os._exit(73)
    raise AssertionError("boundary missed")


def interruption(path):
    report = {}
    for number,phase in enumerate(("staged","committed","received"),71):
        db = path/(phase+".sqlite")
        cfg = config(db,limit=4)
        with Runtime(cfg) as rt:
            for i in range(1,9):
                for r in ROOMS:
                    rt.process(item(r,i,2*i-2))
            before=keys(rt)
        proc = subprocess.run([sys.executable,"-B",__file__,"--child",str(db),phase],timeout=25)
        assert proc.returncode==number
        with Runtime(cfg) as rt:
            assert rt.store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
            restored=keys(rt)
            assert before.items() <= restored.items()
            if phase=="staged":
                assert before==restored and not rt.health()["active"]
                rt.process(item(R,9,16,67))
            else:
                assert rt.health()["active"]==1
                assert len(restored)==len(before)+3
                assert rt.process(item(R,9,18,67)) is None
            assert rt.monitor.rooms[SRC,R].severity=="CRITICAL"
            expected=keys(rt)
            sink=MockBackend()
            if phase=="received":
                receipt=json.loads((path/"receipt.json").read_text())
                assert receipt["idempotency_key"] in expected and sink.send(receipt).accepted
            assert rt.store.deliver(sink,budget=100)==len(expected)
            assert set(sink.received)==set(expected) and not keys(rt)
            report[phase]=dict(child_exit=number,before=len(before),restored=len(restored),
                               unique_after_replay=len(sink.received),active=rt.health()["active"])
    return report


def loss_and_worker(path):
    # Block the initial mock ACK until a complete three-room burst has committed.
    class Service(MockBackend):
        binding=BIND
        status="response"
        def send(self,msg):
            self.calls+=1
            if self.calls==1:
                super().send(msg)
                self.waiting.set()
                if not self.release.wait(15):
                    raise TimeoutError()
                raise ConnectionError("injected ACK loss")
            if self.calls==2:
                self.status="unavailable"
                return Ack(msg["idempotency_key"],False)
            self.status="response"
            return super().send(msg)

    def until(worker,predicate,limit=12):
        deadline=time.monotonic()+limit
        while not predicate():
            worker.poll()
            assert time.monotonic()<deadline
            time.sleep(.002)

    sink=Service()
    sink.calls=0
    sink.waiting,sink.release=Event(),Event()
    cfg=config(path/"background.sqlite",limit=4)
    with Runtime(cfg) as rt, Runtime(config()) as ref:
        worker=rt.start_delivery(lambda:sink,budget=400,rate=100)
        t=time.perf_counter()
        try:
            for i in range(1,41):
                for room in ROOMS:
                    x=item(room,i,2*i,65 if 20<=i<25 else None)
                    assert rt.process(x)==ref.process(x)
                    if i==1 and room==R:
                        assert sink.waiting.wait(3)
            lag=time.perf_counter()-t
            checkpoint=keys(rt)
            assert len(checkpoint)>120 and rt.counts["open"]==3
            assert rt.counts["close"]==3 and len(sink.received)==1
        finally:
            sink.release.set()
        until(worker,lambda:worker.paused=="adapter_error")
        assert keys(rt)==checkpoint
        worker.resume()
        until(worker,lambda:worker.paused=="unavailable")
        assert keys(rt)==checkpoint
        queued=rt.store.counts()
        t=time.perf_counter()
        worker.resume()
        until(worker,lambda:not rt.store.status()["outstanding"])
        elapsed=time.perf_counter()-t
        assert set(sink.received)==set(checkpoint) and sink.calls==len(checkpoint)+2
        return dict(identical_decisions=120,blocked_interval_s=round(lag,4),queue=queued,
                    calls=sink.calls,unique=len(sink.received),drain_s=round(elapsed,4),
                    mock_acks_s=round(len(checkpoint)/elapsed,2),rate_limit=100,manual_resumes=2)


def pacing(path):
    # Compare service ceiling with burst + sparse polls at the public default rate.
    class Local(MockBackend):
        binding=BIND
    sink=Local()
    with Runtime(config(path/"pacing.sqlite")) as rt:
        for i in range(1,10):
            for r in ROOMS:
                rt.process(item(r,i,i*2))
        worker=rt.start_delivery(lambda:sink,budget=100)
        t=time.monotonic()
        for i in range(13):
            time.sleep(max(0,t+i-time.monotonic()))
            for _ in range(3):
                worker.poll()
        secs=time.monotonic()-t
        sent=100-worker.remaining
        assert sent<=13
        return dict(wall_s=round(secs,3),poll_bursts=13,polls_per_burst=3,started=sent,
                    acknowledged=rt.store.stats["acknowledged"],configured_rate=worker.rate,
                    starts_per_elapsed_s=round((sent-1)/secs,3),outstanding=rt.store.status()["outstanding"])


def retry(path):
    with Runtime(config(path/"retry.sqlite")) as rt:
        rt.process(item(R,1,0,64))
        row=rt.store.next_delivery(100)
        assert rt.store.complete_delivery(row,Ack("wrong",True),100)==(False,False)
        assert rt.store.complete_delivery(row,Ack(row[0],True),101)==(False,False)
        updated=rt.store.next_delivery(101)
        assert updated[0]==row[0] and updated[3]==1
        assert rt.store.complete_delivery(updated,Ack(row[0],True),101)==(True,True)
        assert rt.store.complete_delivery(updated,Ack(row[0],True),101)==(False,False)
        return dict(rt.store.stats)


def contention(path):
    cfg=config(path/"lock.sqlite")
    with Runtime(cfg) as rt:
        rt.process(item(R,1,0,64))
        t=time.perf_counter()
        rejects(sqlite3.OperationalError,lambda:Runtime(cfg))
        elapsed=time.perf_counter()-t
        remain=keys(rt)
        rt.process(item(R,2,2,64))
        assert remain.items()<=keys(rt).items()
    with Runtime(cfg) as rt:
        assert rt.health()["active"]==1
    return dict(second_writer_denied_ms=round(elapsed*1000,2),prior_incident_recovered=True)


def security(path):
    cfg=config(path/"scope.sqlite")
    with Runtime(cfg) as rt:
        assert rt.process(item("B41-F1-R4",1,0,67)) is None
        assert rt.process(replace(item(R,1,0,67),source=replace(SRC,name="mock-serial:other"))) is None
        assert not keys(rt) and rt.counts["registration_rejected"]==2
        rt.process(item(R,1,0,65))
        state=snapshot(rt,1000)
        assert state["expires_ms"]-state["updated_ms"]==35000
    rejects(ValueError,lambda:Runtime(replace(cfg,binding=replace(BIND,acquisition_id=BIND.demo_id[:-1]+"3"))))
    events=list(decode(SRC,[b"x"*257+b"\n",b"\xff\n",b"DATA,broken\n",b"DATA,B41-F1-R1,2,25.0,40.0,4400,21\n"]))
    assert [x.kind.value for x in events]==["malformed"]*3+["invalid"]
    rejects(ValueError,lambda:load(MODEL,"0"*64))
    with Runtime(replace(config(),trusted_sha256="0"*64)) as rt:
        assert rt.health()["effective"]=="rule" and rt.process(item(R,1,0,68))[0].severity=="CRITICAL"
    with Runtime(replace(cfg,mode="rule",review_policy="persistent")) as rt:
        assert rt.health()["active"]==1
    return dict(wrong_source_and_room_rejected=2,other_acquisition_denied=True,
                frame_classes=[x.kind.value for x in events],bad_pin_rule_fallback=True,
                status_ttl_ms=35000,changed_mode_policy_can_reopen=True)


def budget(path):
    epoch = datetime(2026,12,15,12,tzinfo=quota.PACIFIC).timestamp()
    fixed=SimpleNamespace(time=lambda:epoch,monotonic=lambda:1.)
    with patch.object(quota,"time",fixed):
        b=quota.WriteBudget.initialize(path/"ledger.sqlite","demo-validation",limit=60,reserve=6)
        def charge(kind):
            try:
                b.charge(kind)
                return "accepted"
            except quota.BudgetStop as e:
                return str(e)
        with ThreadPoolExecutor(3) as pool:
            regular=list(pool.map(charge,["telemetry"]*80))
            priority=list(pool.map(charge,["incident"]*15))
        assert regular.count("accepted")==54 and regular.count("priority_reserve")==26
        assert priority.count("accepted")==6 and priority.count("daily_budget")==9
        assert sum(b.usage().values())==60
        with closing(sqlite3.connect(b.path)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            assert charge("marker")=="budget_storage"
        rejects(quota.BudgetStop,lambda:quota.WriteBudget(b.path,"demo-different"))
        with Runtime(config(path/"over.sqlite",limit=4)) as rt:
            class Capped:
                binding=BIND
                def send(self,msg):
                    self.status=charge(msg["kind"])
                    return Ack(msg["idempotency_key"],False)
            worker=rt.start_delivery(Capped,budget=20)
            rt.process(item(R,1,0))
            deadline=time.monotonic()+3
            while not worker.paused:
                worker.poll()
                time.sleep(.002)
                assert time.monotonic()<deadline
            assert worker.paused=="daily_budget"
            for i in range(2,21):
                for room in ROOMS:
                    rt.process(item(room,i,i*2,65))
            assert rt.health()["active"]==3 and rt.store.counts()["deferred"]>0
            return dict(charges=b.usage(),reserve_stops=26,daily_stops=9,lock_fail_closed=True,
                        quota_paused=worker.paused,active_after_cap=3,queue=rt.store.counts())


def reboot(path):
    samples=[]
    for head in (1,2,10,32,64,65,66,80,128):
        with Runtime(config()) as rt:
            for seq in range(1,head+1):
                rt.process(item(R,seq,seq*2))
            for seq in range(1,head+2):
                at=(head+seq)*2
                out=rt.process(item(R,seq,at,66))
                if out:
                    assert out[0].severity=="CRITICAL"
                    samples.append(dict(prior_head=head,ignored=seq-1,first_critical_delay_s=(seq-1)*2,
                                        restart_reason="POSSIBLE_RESTART" in out[0].reasons))
                    break
                rt.process(Input(SRC,at,silent_room=R))
            else:
                raise AssertionError("no accepted post-reboot sequence")
    with Runtime(config()) as rt:
        for seq in range(1,81):
            rt.process(item(R,seq,2*seq))
        old=rt.process(item(R,1,162,66))
        assert old and "POSSIBLE_RESTART" in old[0].reasons
    with Runtime(config()) as rt:
        rt.process(item(R,10,1))
        rt.process(item(R,12,2))
        ignored=[rt.process(item(R,i,j,65)) is None for j,i in enumerate((12,11,9),3)]
        assert all(ignored)
    return dict(reboot=samples,old_seq1_indistinguishable_from_restart=bool(old),
                duplicate_late_out_of_order_ignored=ignored)


def changed_baseline(path):
    results={}
    for label,opt in [("falling",config()),("unknown",replace(config(),settings=Settings(capacity=3)))]:
        with Runtime(opt) as rt:
            rt.process(item(R,1,0,66))
            closed=None
            for i in range(2,102):
                s,_=rt.process(item(R,i,(i-1)*2))
                if s.transition and s.transition.action=="close" and closed is None:
                    closed=(i-1)*2
            results[label]=dict(close_s=closed,end_health=s.health,active=rt.health()["active"],
                                 effective=rt.health()["effective"])
    # Same final suffix with and without a checkpoint reopen at a learned reference.
    cfg=config(path/"reference.sqlite")
    with Runtime(cfg) as saved, Runtime(config()) as unbroken:
        for i in range(1,31):
            x=item(R,i,2*i)
            assert saved.process(x)==unbroken.process(x)
        assert saved.monitor.rooms[SRC,R].baseline.ready
        # Keep the control running through a separate Runtime instance below.
    with Runtime(config()) as control, Runtime(cfg) as restored:
        for i in range(1,31):
            control.process(item(R,i,2*i))
        for i in range(31,36):
            x=item(R,i,2*i,33.0,570)
            a,b=control.process(x)[0],restored.process(x)[0]
        results["after_reference_loss"]=dict(continuous=a.severity,reopened=b.severity)
    return results


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    logging.disable(logging.CRITICAL)
    if sys.argv[1]=="--child":
        target=Path(sys.argv[2]).resolve()
        if (target.parent.parent!=Path(tempfile.gettempdir()).resolve()
                or not target.parent.name.startswith("fg-d04-fault-")
                or target.name not in ("staged.sqlite","committed.sqlite","received.sqlite")):
            raise ValueError("child requires a disposable validation target")
        crash(target,sys.argv[3])
    else:
        env=start()
        data={}
        with tempfile.TemporaryDirectory(prefix="fg-d04-fault-") as tmp:
            for fn in (interruption,loss_and_worker,retry,contention,security,budget,reboot,
                       changed_baseline,pacing):
                t=time.perf_counter()
                data[fn.__name__]=dict(result=fn(Path(tmp)),elapsed_s=round(time.perf_counter()-t,4))
                print("PASS",fn.__name__,flush=True)
        finish(env,"faults.json",dict(checks=data))
