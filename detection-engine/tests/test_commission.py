"""Offline Batch M acceptance. No live ADC discovery, project lookup or network."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from detection_engine import operational as op, quota
from detection_engine.delivery import Ack
from detection_engine.firestore_emulator import api
from detection_engine.quota import BudgetStop, WriteBudget
from detection_engine.runtime import Runtime
from detection_engine.runtime_status import snapshot
from detection_engine.settings import Polarity, Settings
from test_session_status import BOUND, config, push
from test_background import until

PROJECT = "fg-example"
REGION = "asia-south1"
BINDING = replace(BOUND, environment="operational", destination=PROJECT+"/"+REGION)


@pytest.fixture(autouse=True)
def safe(monkeypatch):
    # Guarantee that even an accidental call to the real factory cannot discover ADC.
    monkeypatch.setattr(op.google.auth, "default", lambda **kw: pytest.fail("ADC discovery attempted"))
    monkeypatch.setattr(op.firestore, "Client", lambda **kw: pytest.fail("network attempted"))
    monkeypatch.setattr(op.firestore_admin_v1, "FirestoreAdminClient",
                        lambda **kw: pytest.fail("metadata network attempted"))
    for name in ("GCLOUD_PROJECT", "GOOGLE_APPLICATION_CREDENTIALS", "FIREBASE_CONFIG",
                 "FIREBASE_AUTH_EMULATOR_HOST", "FIRESTORE_EMULATOR_HOST", "FIREBASE_TOKEN",
                 "DATASTORE_EMULATOR_HOST", "FIREBASE_EMULATOR_HUB", "GOOGLE_CLOUD_UNIVERSE_DOMAIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT",PROJECT)
    monkeypatch.setenv("FIREGUARD_COMMISSION",BINDING.destination+"/"+BINDING.demo_id)
    clock = SimpleNamespace(wall=epoch("2026-12-16T18:00:00+00:00"), mono=0.)
    monkeypatch.setattr(quota, "time", SimpleNamespace(time=lambda:clock.wall,monotonic=lambda:clock.mono))
    return clock


def epoch(text):
    return datetime.fromisoformat(text).timestamp()


def plan(tmp_path, limit=18000, reserve=None):
    budget = WriteBudget.initialize(tmp_path/"quota.sqlite",PROJECT,limit=limit,reserve=reserve)
    return op.Commission(BINDING,PROJECT,REGION,"sender@fg-example.iam.gserviceaccount.com",
                         "reporter@fg-example.iam.gserviceaccount.com",budget,enabled=True)


def metadata():
    return SimpleNamespace(name="projects/fg-example/databases/(default)",location_id=REGION,
                           type_=op.Database.DatabaseType.FIRESTORE_NATIVE,
                           database_edition=op.Database.DatabaseEdition.STANDARD)


class Documents:
    def __init__(self):
        self.saved = {}
        self.lose = False
        self.project = PROJECT
        self._emulator_host = None

    def document(self, path):
        def write(data, *, timeout, retry):
            assert timeout == 2 and retry is None
            self.saved[path] = data
            if self.lose and "/events/" in path:
                self.lose = False
                raise TimeoutError
            return SimpleNamespace(update_time=1)

        def create(data, **options):
            if path in self.saved:
                raise api.AlreadyExists("exists")
            return write(data,**options)

        def get(*,timeout,retry):
            assert timeout == 2 and retry is None
            return SimpleNamespace(exists=path in self.saved,to_dict=lambda:self.saved.get(path))
        return SimpleNamespace(get=get,create=create,set=write)

    def close(self):
        pass


@pytest.fixture
def sdk(monkeypatch,safe):
    db = Documents()
    admin = MagicMock()
    admin.__enter__.return_value.get_database.return_value = metadata()
    monkeypatch.setattr(op, "_credentials",lambda plan,principal:object())
    monkeypatch.setattr(op.firestore_admin_v1,"FirestoreAdminClient",lambda **kw:admin)
    monkeypatch.setattr(op.firestore,"Client",lambda **kw:db)
    return db


def test_all_categories_share_one_durable_limit(tmp_path):
    p = plan(tmp_path,7,0)
    for kind in quota.KINDS:
        p.budget.charge(kind)
    reopened = WriteBudget(p.budget.path,PROJECT)
    assert reopened.usage() == dict.fromkeys(quota.KINDS,1)
    with pytest.raises(BudgetStop,match="daily_budget"):
        reopened.charge("incident")
    with pytest.raises(FileExistsError):
        WriteBudget.initialize(p.budget.path,PROJECT)
    with pytest.raises(BudgetStop):
        WriteBudget(p.budget.path,"different")
    with pytest.raises(FileNotFoundError):
        WriteBudget(tmp_path/"other.sqlite",PROJECT)


@pytest.mark.parametrize("boundary",["2026-03-09T07:00:00+00:00","2026-11-02T08:00:00+00:00"])
def test_pacific_days_and_reset_guard(tmp_path,boundary,safe):
    safe.wall = epoch(boundary)-180
    b = plan(tmp_path,1).budget
    b.charge("incident")
    assert quota.quota_day(safe.wall) != quota.quota_day(safe.wall+181)
    safe.wall += 180
    safe.mono += 180
    with pytest.raises(BudgetStop,match="budget_boundary"):
        b.charge("incident")
    safe.wall += 180
    safe.mono += 180
    b.charge("incident")
    assert b.usage()=={"incident":1}


def test_wall_clock_jump_and_restart_rollback(tmp_path,safe):
    b = plan(tmp_path).budget
    b.charge("status")
    safe.wall += 86400
    with pytest.raises(BudgetStop,match="budget_clock"):
        b.charge("incident")
    safe.wall -= 86460
    with pytest.raises(BudgetStop,match="budget_clock"):
        WriteBudget(b.path,PROJECT).charge("marker")


def test_long_gap_requires_explicit_day_review(tmp_path,safe):
    b = plan(tmp_path).budget
    b.charge("status")
    safe.wall += 3*86400
    with pytest.raises(BudgetStop,match="budget_clock"):
        WriteBudget(b.path,PROJECT).charge("marker")
    reviewed = WriteBudget(b.path,PROJECT,reviewed_day=quota.quota_day(safe.wall))
    reviewed.charge("status")
    assert reviewed.usage()=={"status":1}


def test_simultaneous_sessions_cannot_overspend(tmp_path):
    b = plan(tmp_path,10,0).budget
    def attempt(n):
        try:
            WriteBudget(b.path,PROJECT).charge("status" if n%2 else "telemetry")
            return 1
        except BudgetStop:
            return 0
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(attempt,range(40)))==10
    assert sum(b.usage().values())==10


@pytest.mark.parametrize("flag",["FIRESTORE_EMULATOR_HOST","FIREBASE_AUTH_EMULATOR_HOST",
    "GOOGLE_APPLICATION_CREDENTIALS","GOOGLE_CLOUD_PROJECT","FIREGUARD_COMMISSION","GCLOUD_PROJECT"])
def test_environment_rejected_before_credentials(tmp_path,monkeypatch,flag):
    p = plan(tmp_path)
    monkeypatch.setenv(flag,"wrong")
    with pytest.raises(ValueError):
        p.event_writer()


def test_fail_closed_commission_and_location(tmp_path):
    p=plan(tmp_path)
    for options in ({"enabled":False},{"binding":BOUND},{"project":"other-project"},
                    {"location":"asia-south2"},{"sender":p.reporter},{"reporter":"wrong"}):
        with pytest.raises(ValueError):
            replace(p,**options).event_writer()
    op._check_database(p,metadata())
    for key in ("location_id","name","type_","database_edition"):
        db=metadata()
        setattr(db,key,"wrong")
        with pytest.raises(ValueError):
            op._check_database(p,db)


def test_ambiguous_create_duplicate_conflict_and_shared_status(tmp_path,sdk):
    p=plan(tmp_path)
    with Runtime(replace(config(tmp_path),binding=BINDING,settings=Settings(polarity=Polarity.FALLING))) as rt:
        push(rt,1,source=BINDING.source)
        row=rt.store.next_delivery(0)
        body=json.loads(row[1])
        adapter=p.event_writer()
        sdk.lose=True
        assert not adapter.send(body).accepted and adapter.status=="deadline"
        original=dict(sdk.saved)
        assert adapter.send(body)==Ack(row[0],True) and adapter.status=="duplicate"
        body["payload"]["advisory"]["score"]=.123
        assert adapter.send(body)==Ack(row[0],False,False)
        assert sdk.saved==original
        p.status_writer(BINDING).publish(snapshot(rt,time.time()))
        assert p.budget.usage()=={"marker":1,"telemetry":3,"status":1}
        with pytest.raises(ValueError):
            rt.store.deliver(adapter)


def test_remaining_transition_budget_under_full_telemetry(tmp_path,sdk):
    p=plan(tmp_path,4,3)
    cfg=replace(config(tmp_path),binding=BINDING,settings=Settings(polarity=Polarity.FALLING))
    with Runtime(cfg) as rt:
        for n in range(1,5):
            push(rt,n,source=BINDING.source)
        original=rt.store.db.execute("SELECT id,body,checksum FROM pending ORDER BY id").fetchall()
        worker=rt.start_delivery(p.event_writer,budget=40,rate=100)
        until(worker,lambda:worker.priority_only)
        from detection_engine.stream import decode
        from detection_engine.runtime import Input
        event,=decode(BINDING.source,[b"DATA,B1-F1-R1,5,25.0,55.0,4095,1850\n"])
        rt.process(Input(BINDING.source,10.,event))
        until(worker,lambda:sum(p.budget.usage().values())==4 and worker.pending is None)
        assert p.budget.usage()==dict(marker=1,incident=1,severity=1,health=1)
        assert rt.health()["active"]==1 and rt.health()["dead"]==0
        saved=rt.store.db.execute("SELECT id,body,checksum FROM pending ORDER BY id").fetchall()
        assert set(original)<=set(saved) and len(saved)==5
        with pytest.raises(BudgetStop):
            p.status_writer(BINDING).publish(snapshot(rt,time.time()))
    with Runtime(cfg) as rt:
        worker=rt.start_delivery(p.event_writer,budget=10)
        until(worker,lambda:worker.paused)
        assert worker.paused=="daily_budget"
        assert push(rt,6,source=BINDING.source)
        assert rt.health()["outstanding"]>=6 and rt.health()["deferred"]
        assert not rt.failed and not rt.health()["dead"]


def test_distinct_sessions_same_project(tmp_path,sdk,monkeypatch):
    first=plan(tmp_path,2,0)
    first.event_writer().ensure_binding()
    second=replace(BINDING,demo_id=str(uuid4()),acquisition_id=str(uuid4()))
    monkeypatch.setenv("FIREGUARD_COMMISSION",second.destination+"/"+second.demo_id)
    replace(first,binding=second).event_writer().ensure_binding()
    assert len(sdk.saved)==2 and first.budget.usage()=={"marker":2}
    with pytest.raises(BudgetStop):
        first.budget.charge("other")


def test_ledger_unavailable_suspends_writes_only(tmp_path,sdk):
    p = plan(tmp_path)
    # An unavailable ledger path must never create a new allowance.
    p.budget.path = tmp_path / "unavailable.sqlite"
    with Runtime(replace(config(tmp_path),binding=BINDING)) as rt:
        push(rt,1,source=BINDING.source)
        before=rt.health()["outstanding"]
        worker=rt.start_delivery(p.event_writer,budget=10)
        until(worker,lambda:worker.paused)
        assert worker.paused=="budget_storage"
        assert not sdk.saved and rt.health()["outstanding"]==before
        assert push(rt,2,source=BINDING.source)
        assert not p.budget.path.exists()


def test_commission_starts_both_workers_without_network(tmp_path,sdk):
    p = plan(tmp_path)
    with Runtime(replace(config(tmp_path),binding=BINDING)) as rt:
        worker,publisher=p.start(rt,attempts=20,rate=100)
        push(rt,1,source=BINDING.source)
        until(worker,lambda:rt.health()["outstanding"]==0 and publisher.sent==1)
        assert p.budget.usage()["status"]==1
        assert p.budget.usage()["telemetry"]==1
        assert any("/runtime/current" in key for key in sdk.saved)


def test_explicit_destination_is_immutable(tmp_path):
    cfg=replace(config(tmp_path),binding=BINDING)
    with Runtime(cfg) as rt:
        push(rt,1,source=BINDING.source)
    for destination in (None,"fg-example/asia-south2","different/asia-south1"):
        with pytest.raises(ValueError,match="checkpoint session mismatch"):
            Runtime(replace(cfg,binding=replace(BINDING,destination=destination)))
