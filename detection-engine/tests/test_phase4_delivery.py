"""Synthetic v2 delivery controls. No SDK clients, ports or pre-existing databases."""
from contextlib import closing
from dataclasses import replace
import json
from threading import Event
import time
from types import SimpleNamespace

import pytest

from detection_engine import runtime_status as status, outbox_v2
from detection_engine.delivery import Ack, MockBackend
from detection_engine.runtime import Runtime
from test_background import until
from test_outbox_v2 import cfg, put, saved, fill
from test_session_status import config as bound, push


def wait_for(check):
    end=time.monotonic()+4
    while not check():
        assert time.monotonic() < end
        time.sleep(.002)


def test_paced_lookahead_requires_no_second_poll(tmp_path):
    class Clocked(MockBackend):
        starts=[]
        def send(self,envelope):
            self.starts.append(time.monotonic())
            return super().send(envelope)
    sink=Clocked()
    with Runtime(cfg(tmp_path)) as rt:
        fill(rt)
        worker=rt.start_delivery(lambda:sink,budget=3,rate=20)
        worker.poll()
        wait_for(lambda:worker.results.qsize()==3)
        assert len(saved(rt))==4
        assert all(b-a >= .049 for a,b in zip(sink.starts,sink.starts[1:]))
        assert rt.health()["dispatch"]["reserved_rows"]==3
        worker.poll()
        assert rt.health()["dispatch"]["acknowledged"]==3
        assert len(saved(rt))==1 and worker.paused=="budget_exhausted"


@pytest.mark.parametrize("fault",["deadline","wrong_key","conflict","invalid","exception"])
def test_worker_stops_before_dependent_after_bad_ack(tmp_path,fault):
    class Sink(MockBackend):
        count=0
        def send(self,env):
            self.count+=1
            key=env["idempotency_key"]
            if fault=="deadline":
                self.status="deadline"
                return Ack(key,False)
            if fault=="wrong_key":
                return Ack("wrong",True)
            if fault=="invalid":
                return Ack(key,True,2)
            if fault=="exception":
                raise TimeoutError
            return Ack(key,False,False)
    sink=Sink()
    with Runtime(cfg(tmp_path)) as rt:
        put(rt,1,4095)
        original=saved(rt)
        worker=rt.start_delivery(lambda:sink,budget=3,rate=100)
        worker.poll()
        wait_for(lambda:not worker.results.empty())
        worker.close()
        assert sink.count==1 and worker.remaining==2
        assert [r[:3] for r in saved(rt)]==[r[:3] for r in original]
        assert rt.health()["active"]==1
        if fault in ("exception","deadline"):
            assert saved(rt)==original and worker.paused in ("adapter_error","deadline")


def test_saturated_telemetry_yields_first_slot_and_fairness_survives_reopen(tmp_path):
    sink=MockBackend()
    with Runtime(cfg(tmp_path)) as rt:
        fill(rt)
        for q in range(5,45):
            # Alternate valid critical and unavailable. ADC rail 4095 is
            # degraded even when present and would not toggle sensor health.
            put(rt,q,2600+q%5,missing=q%2==0)
        original=[json.loads(row[1]) for row in saved(rt)]
        transitions=[e for e in original if e["kind"]!="telemetry"]
        assert len(transitions)>12
        worker=rt.start_delivery(lambda:sink,budget=7,rate=100)
        until(worker,lambda:worker.paused)
        assert list(sink.received.values())==transitions[:7]
    with Runtime(cfg(tmp_path)) as rt:
        worker=rt.start_delivery(lambda:sink,budget=500,rate=100)
        until(worker,lambda:not rt.health()["outstanding"])
    received=list(sink.received.values())
    assert received[7]["kind"]=="telemetry"
    assert [e for e in received if e["kind"]!="telemetry"]==transitions
    assert [e for e in received if e["kind"]=="telemetry"]==[e for e in original if e["kind"]=="telemetry"]


@pytest.mark.parametrize("retry", [True,False])
def test_room_local_fence_does_not_block_unrelated_critical(tmp_path,retry):
    with Runtime(replace(cfg(tmp_path),outbox_limit=16)) as rt:
        for room in ("B1-F1-R1","B1-F1-R2"):
            put(rt,1,4095,room=room)
        first=rt.store.next_delivery(100)
        rt.store.complete_delivery(first,Ack(first[0],False,retry),100)
        batch=rt.store.dispatch_batch(100,3,True)
        assert batch and all(json.loads(row[1])["room"]=="B1-F1-R2" for row in batch)
        assert rt.store.complete_delivery(first,Ack(first[0],True),101)==(False,False)
        if retry:
            assert rt.store.dispatch_batch(101,3,True)[0][0]==first[0]
        else:
            assert rt.health()["reconciliation_required"]


def test_prefetch_does_not_skip_deferred_telemetry_turn(tmp_path):
    with Runtime(cfg(tmp_path)) as rt:
        for q in range(1,40):
            put(rt,q,2600+q%5,missing=q%2==0)
        sink=MockBackend()
        worker=rt.start_delivery(lambda:sink,budget=16,rate=100)
        until(worker,lambda:worker.paused)
        assert [i for i,m in enumerate(sink.received.values(),1)
                if m["kind"]=="telemetry"]==[8,16]


def test_failed_prefetch_admission_is_atomic(tmp_path):
    with Runtime(cfg(tmp_path)) as rt:
        fill(rt)
        put(rt,5,4095)
        before=rt.store.db.execute("SELECT * FROM pending ORDER BY position").fetchall()
        rt.store.db.execute("""CREATE TEMP TRIGGER reject_upgrade BEFORE UPDATE OF deferred ON pending
                              WHEN NEW.priority=0 BEGIN SELECT RAISE(ABORT,'fail'); END""")
        worker=rt.start_delivery(MockBackend,budget=40)
        worker.poll()
        assert worker.paused=="sync_storage_error"
        assert rt.store.db.execute("SELECT * FROM pending ORDER BY position").fetchall()==before
        with pytest.raises(RuntimeError):
            worker.resume()
        assert put(rt,6,4095).incident_id and rt.health()["sync_degraded"]


@pytest.mark.parametrize("retry", [False,True])
@pytest.mark.parametrize("reserve", [False,True])
def test_saturated_transition_fence_cannot_starve_other_room(tmp_path,retry,reserve):
    config=replace(cfg(tmp_path),telemetry_every=0)
    with Runtime(config) as rt:
        for q,gas in enumerate((4095,300,4095),1):
            put(rt,q,gas)
        put(rt,1,4095,room="B1-F1-R2")
        store=rt.store
        first=store.next_delivery(100)
        store.complete_delivery(first,Ack(first[0],False,retry),100)
        before=saved(rt)
        totals=store.counts()
        assert totals["pending"]+totals["dead"]==4 and totals["deferred"]>=3
        batch=store.dispatch_batch(100,3,reserve)
        assert len(batch)==3 and json.loads(batch[0][1])["kind"]=="incident"
        assert all(json.loads(r[1])["room"]=="B1-F1-R2" for r in batch)
        assert store.counts()==totals and saved(rt)==before
        for row in batch:
            assert store.complete_delivery(row,Ack(row[0],True),100)==(True,True)
        retained=[r for r in before if json.loads(r[1])["room"]=="B1-F1-R1"]
    with Runtime(config) as rt:
        assert saved(rt)==retained
        due=rt.store.dispatch_batch(101,3,False)
        if retry:
            assert [r[0] for r in due]==[r[0] for r in retained[:3]]
        else:
            assert not due and rt.health()["reconciliation_required"]


def test_stopped_worker_does_not_send_lookahead(tmp_path):
    entered,release=Event(),Event()
    class Blocked(MockBackend):
        def send(self,envelope):
            entered.set()
            assert release.wait(4)
            return super().send(envelope)
    service=Blocked()
    try:
        with Runtime(cfg(tmp_path)) as rt:
            fill(rt)
            before=saved(rt)
            worker=rt.start_delivery(lambda:service,budget=20,rate=100,shutdown=.02)
            worker.poll()
            assert entered.wait(2)
    finally:
        release.set()
    worker.thread.join(2)
    assert len(service.received)==1 and not worker.thread.is_alive()
    with Runtime(cfg(tmp_path)) as rt:
        assert saved(rt)==before
        assert rt.store.deliver(service)==len(before)==len(service.received)


def test_protected_telemetry_retains_faults_and_critical_without_dropping_transitions(tmp_path):
    counts=[]
    for opt in (False,True):
        c=replace(cfg(tmp_path),database=tmp_path/f"{opt}.db",telemetry_every=30,protect_telemetry=opt)
        with Runtime(c) as rt:
            for n in range(1,53):
                put(rt,n,4095 if n in (47,48) else 320+n%5,missing=n==41)
            msgs=[json.loads(r[1]) for r in saved(rt)]
            seq={m["payload"]["sequence"] for m in msgs if m["kind"]=="telemetry"}
            if opt:
                assert {30,41,47,48,49}<=seq and 28 not in seq
            else:
                assert seq=={30}
            counts.append([m for m in msgs if m["kind"]!="telemetry"])
    assert counts[0]==counts[1]


def test_checkpoint_pressure_exposed_and_critical_still_committed(tmp_path,monkeypatch):
    monkeypatch.setattr(outbox_v2,"shutil",SimpleNamespace(disk_usage=lambda _:SimpleNamespace(free=1)))
    with Runtime(bound(tmp_path)) as rt:
        push(rt,1)
        assert rt.health()["storage_pressure"] and rt.health()["storage_margin_bytes"]<0
        assert status.snapshot(rt,100)["storage"]=="degraded"
    with Runtime(cfg(tmp_path)) as rt:
        assert put(rt,1,4095).incident_id and rt.health()["storage_pressure"]
        assert any(json.loads(row[1])["kind"]=="incident" for row in saved(rt))


def test_stable_status_coalesces_and_recovers_immediately_on_change(tmp_path,monkeypatch):
    now=[0]
    sent=[]
    healthy=dict(detection="healthy", acquisition="healthy",sync="healthy",storage="healthy",
                 pending=0,deferred=0,dead=0)
    def data(rt,t):
        return dict(healthy,updated_ms=int(t*1000),expires_ms=int((t+35)*1000))
    monkeypatch.setattr(status,"monotonic",lambda:now[0])
    monkeypatch.setattr(status,"snapshot",data)
    factory=lambda b:SimpleNamespace(publish=sent.append,close=lambda:None)
    with Runtime(bound(tmp_path)) as rt, closing(status.StatusPublisher(rt,factory=factory)) as pub:
        pub.poll()
        wait_for(lambda:pub.sent==1)
        now[0]=15
        assert not pub.poll() and pub.coalesced==1
        now[0]=20
        assert pub.poll()
        wait_for(lambda:pub.sent==2)
        now[0]=35
        healthy["acquisition"]="degraded"
        assert pub.poll()
        wait_for(lambda:pub.sent==3)
        assert sent[-1]["acquisition"]=="degraded"


def test_status_refresh_rechecks_expiry_and_keeps_latest(tmp_path,monkeypatch):
    entered,release=Event(),Event()
    now=[0]
    sent=[]
    def factory(binding):
        entered.set()
        assert release.wait(4)
        return SimpleNamespace(publish=sent.append,close=lambda:None)
    monkeypatch.setattr(status,"monotonic",lambda:now[0])
    monkeypatch.setattr(status,"time",lambda:1000+now[0])
    with Runtime(bound(tmp_path)) as rt, closing(status.StatusPublisher(rt,factory=factory)) as pub:
        assert pub.poll() and entered.wait(2)
        now[0]=15
        assert pub.poll()
        now[0]=30
        assert not pub.poll() and pub.replaced==1
        now[0]=36
        release.set()
        wait_for(lambda:pub.sent==1)
        assert sent[0]["updated_ms"]==1030000 and pub.expired==1


def test_status_setup_uses_newest_snapshot_even_before_ttl(tmp_path,monkeypatch):
    entered, release = Event(), Event()
    now=[0]
    sent=[]
    def factory(binding):
        entered.set()
        assert release.wait(4)
        return SimpleNamespace(publish=sent.append,close=lambda:None)
    monkeypatch.setattr(status,"monotonic",lambda:now[0])
    monkeypatch.setattr(status,"time",lambda:1000+now[0])
    with Runtime(bound(tmp_path)) as rt, closing(status.StatusPublisher(rt,factory=factory)) as pub:
        assert pub.poll() and entered.wait(2)
        now[0]=15
        push(rt,1)
        assert pub.poll()
        release.set()
        wait_for(lambda:pub.sent>=1)
        assert len(sent)==1 and sent[0]["updated_ms"]==1015000 and pub.replaced==1
        assert sent[0]["pending"]==rt.health()["pending"]>0
