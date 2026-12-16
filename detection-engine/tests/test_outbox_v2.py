"""Production continuity tests on disposable databases, no external services."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import time

import pytest

from detection_engine import gateway
from detection_engine.checkpoint import migrate, restore
from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend
from detection_engine.fusion import Severity
from detection_engine.runtime import Config, Runtime, Input
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode

SRC = Source("mock-serial:demo", True)
ROOM = "B1-F1-R1"


def cfg(path):
    return Config(database=path / "test.sqlite", continuity=True, telemetry_every=1,
                  outbox_limit=4, settings=Settings(polarity=Polarity.FALLING))


def put(rt, seq, gas=320, *, fixed=False, missing=False, room=ROOM):
    n = 0 if fixed else seq % 3
    fields = "nan,nan,-1,-1" if missing else f"25.{n},55.{n},{gas},{1850+n}"
    event, = decode(SRC, [f"DATA,{room},{seq},{fields}\n".encode()])
    assert event.reading
    return rt.process(Input(SRC, 2.*seq, event))[0]


def saved(rt):
    return rt.store.db.execute("SELECT id,body,checksum,attempts,due,dead "
                               "FROM pending ORDER BY rowid").fetchall()


def fill(rt):
    for seq in range(1, 5):
        put(rt, seq)
    assert rt.health()["pending"] == 4


def test_v1_backup_upgrade_restore_and_refusals(tmp_path):
    config = cfg(tmp_path)
    legacy = replace(config, continuity=False)
    with Runtime(legacy) as rt:
        snap = put(rt, 1, 4095)
        for terminal in (True, False):
            row = rt.store.next_delivery(0)
            rt.store.complete_delivery(row, Ack(row[0], False, not terminal), 0)
        original = saved(rt)
        state = rt.store.db.execute("SELECT * FROM rooms").fetchall()
    with pytest.raises(ValueError):
        Runtime(config)
    backup = tmp_path / "old.sqlite"
    expected = migrate(config.database, backup, config.settings)
    with Runtime(config) as rt:
        assert rt.health()["active"] == 1 and rt.health()["dead"] == 1
        assert rt.monitor.rooms[SRC, ROOM].incident == snap.incident_id
        assert saved(rt) == original and rt.store.db.execute("SELECT * FROM rooms").fetchall() == state
        assert rt.store.deliver(MockBackend(), now=0) == 0
    with pytest.raises(ValueError):
        Runtime(legacy)
    with pytest.raises(ValueError):
        migrate(config.database, tmp_path / "other.sqlite", config.settings)
    with pytest.raises(FileExistsError):
        restore(backup, config.database, expected)
    with pytest.raises(ValueError):
        restore(backup, tmp_path / "invalid.sqlite", "wrong")
    restored = tmp_path / "recover.sqlite"
    restore(backup, restored, expected)
    with Runtime(replace(legacy, database=restored)) as rt:
        assert saved(rt) == original and rt.store.db.execute("SELECT * FROM rooms").fetchall() == state


def test_interrupted_upgrade_restarts_as_v1(tmp_path):
    legacy = replace(cfg(tmp_path), continuity=False)
    with Runtime(legacy) as rt:
        fill(rt)
        before = saved(rt)
    child = """
import os, sys
from pathlib import Path
from detection_engine import checkpoint
from detection_engine.settings import Settings, Polarity
original = checkpoint.upgrade_schema
def interrupt(db):
    original(db)
    os._exit(73)
checkpoint.upgrade_schema = interrupt
checkpoint.migrate(Path(sys.argv[1]), Path(sys.argv[2]), Settings(polarity=Polarity.FALLING))
"""
    backup = tmp_path / "pre.sqlite"
    result = subprocess.run([sys.executable, "-B", "-c", child, str(legacy.database), str(backup)],
                            timeout=20)
    assert result.returncode == 73
    with Runtime(legacy) as rt:
        assert rt.store.db.execute("PRAGMA user_version").fetchone() == (1,)
        assert saved(rt) == before
    restore(backup, tmp_path / "verified.sqlite", Path(str(backup)+".sha256").read_text().strip())
    migrate(legacy.database, tmp_path / "retry.sqlite", legacy.settings)
    with Runtime(cfg(tmp_path)) as rt:
        assert saved(rt) == before


@pytest.mark.parametrize("boundary", ["local", "promotion", "confirmed"])
def test_abrupt_exit(tmp_path, boundary):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        fill(rt)
        original = saved(rt)
    program = """
import os, sys
from test_outbox_v2 import Runtime, cfg, Path, put, MockBackend
with Runtime(cfg(Path(sys.argv[1]))) as rt:
    if sys.argv[2] == 'local':
        def stop(sql):
            if sql.startswith('INSERT INTO pending'):
                os._exit(72)
        rt.store.db.set_trace_callback(stop)
    put(rt, 5, 4095)
    if sys.argv[2] == 'confirmed':
        assert rt.store.deliver(MockBackend(), budget=1) == 1
        assert rt.store.promote() == 1
    os._exit(73)
"""
    result = subprocess.run([sys.executable, "-B", "-c", program, str(tmp_path), boundary],
                            cwd=Path(__file__).parent, timeout=20)
    assert result.returncode == (72 if boundary == "local" else 73)
    with Runtime(config) as rt:
        assert rt.store.db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        if boundary == "local":
            assert saved(rt) == original and rt.health()["active"] == 0
        else:
            assert rt.health()["active"] == 1
            assert rt.store.deliver(MockBackend()) == (7 if boundary == "confirmed" else 8)


def test_critical_when_all_dead_and_lower_limit(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        fill(rt)
        for _ in range(4):
            row = rt.store.next_delivery(0)
            rt.store.complete_delivery(row, Ack(row[0], False, False), 0)
        before = saved(rt)
        snap = put(rt, 5, 4095)
        assert snap.severity == Severity.CRITICAL
        assert rt.health()["deferred"] == 4 and rt.health()["reconciliation_required"]
    with Runtime(config) as rt:
        assert saved(rt)[:4] == before and rt.store.deliver(MockBackend()) == 0
        assert rt.health()["active"] == 1
    with Runtime(replace(config, outbox_limit=8)) as rt:
        assert rt.store.deliver(MockBackend()) == 4 and saved(rt) == before


def test_retry_wrong_key_stale_completion_and_duplicate(tmp_path):
    with Runtime(cfg(tmp_path)) as rt:
        fill(rt)
        put(rt, 5, 4095)
        original = saved(rt)
        messages = [json.loads(r[1]) for r in original]
        rt.store.commit(rt.monitor, (SRC, ROOM), messages)
        assert saved(rt) == original
        messages[-1]["payload"]["advisory"]["score"] = .25
        with pytest.raises(ValueError, match="conflicting"):
            rt.store.commit(rt.monitor, (SRC, ROOM), messages)
        assert saved(rt) == original
        waiting = rt.store.db.execute("SELECT id,body,checksum,attempts,due FROM pending "
                                     "WHERE deferred=1").fetchone()
        assert rt.store.complete_delivery(waiting, Ack(waiting[0], True), 0) == (False, False)
        head = rt.store.next_delivery(0)
        receiver = MockBackend()
        ack = receiver.send(json.loads(head[1]))
        rt.store.complete_delivery(head, Ack("wrong", True), 0)
        assert rt.store.stats["invalid_acks"] == 1
        assert rt.store.complete_delivery(head, ack, 0) == (False, False)
        assert saved(rt)[0][:3] == head[:3]
        assert rt.store.deliver(receiver, now=1) == 8 and len(receiver.received) == 8


def test_fairness_survives_restart_and_does_not_reorder_transitions(tmp_path):
    config = cfg(tmp_path)
    backend = MockBackend()
    with Runtime(config) as rt:
        fill(rt)
        for seq in range(5, 61):
            put(rt, seq, missing=seq % 2 == 1)
        waiting = [json.loads(r[1]) for r in saved(rt)]
        transitions = [m for m in waiting if m["kind"] != "telemetry"]
        assert len(transitions) > 20
        assert rt.store.deliver(backend, budget=8) == 8
    with Runtime(config) as rt:
        assert rt.store.deliver(backend, budget=1) == 1
        assert list(backend.received.values())[-1]["kind"] == "telemetry"
        assert rt.store.deliver(backend, budget=500) == len(waiting)-9
        received = list(backend.received.values())
        assert [m for m in received if m["kind"] != "telemetry"] == transitions
        assert [m for m in received if m["kind"] == "telemetry"] == [
            m for m in waiting if m["kind"] == "telemetry"]
        assert rt.health()["oldest_outstanding_age_s"] is None


def test_retry_and_terminal_predecessor_are_respected(tmp_path):
    with Runtime(cfg(tmp_path)) as rt:
        fill(rt)
        for i, gas in enumerate([805]*3 + [4095] + [320]*4, 5):
            put(rt, i, gas)
        before = [json.loads(r[1]) for r in saved(rt)]
        assert [m["payload"]["action"] for m in before if m["kind"] == "incident"] == [
            "open", "escalate", "close"]
        receiver = MockBackend()
        rt.store.deliver(receiver, budget=1, now=0)
        head = rt.store.next_delivery(0)
        assert json.loads(head[1])["payload"]["action"] == "open"
        rt.store.complete_delivery(head, Ack(head[0], False), 0)
        rt.store.deliver(receiver, now=0)
        assert all(m["kind"] == "telemetry" for m in receiver.received.values())
        other = json.loads(head[1])
        other["payload"]["advisory"]["score"] = .75
        assert receiver.send(other).accepted
        rt.store.deliver(receiver, now=2)
        assert rt.health()["dead"] == 1
        assert receiver.received[head[0]] == other
        assert all(m["kind"] == "telemetry" or m == other for m in receiver.received.values())
        assert any(json.loads(r[1])["kind"] == "incident" and
                   json.loads(r[1])["payload"]["action"] == "close" for r in saved(rt))


def test_physical_full_rolls_back_local_group(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        fill(rt)
        db = rt.store.db
        before = saved(rt)
        db.execute("CREATE TABLE pressure(data BLOB)")
        pages, = db.execute("PRAGMA page_count").fetchone()
        assert db.execute(f"PRAGMA max_page_count={pages}").fetchone()[0] == pages
        db.execute("""CREATE TEMP TRIGGER force_full BEFORE INSERT ON pending
                      BEGIN INSERT INTO pressure VALUES(zeroblob(262144)); END""")
        with pytest.raises(sqlite3.OperationalError) as failure:
            put(rt, 5, 4095)
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_FULL
        assert rt.health()["persistence_failed"] and rt.health()["counters"]["sqlite_full"] == 1
        assert saved(rt) == before
        with pytest.raises(RuntimeError):
            put(rt, 6)
    with Runtime(config) as rt:
        assert saved(rt) == before and rt.health()["active"] == 0
        assert put(rt, 5, 4095).severity == Severity.CRITICAL


@pytest.mark.parametrize("worker", [False, True])
def test_post_commit_failure_pauses_only_sync(tmp_path, worker):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        rt.store.db.execute("""CREATE TEMP TRIGGER deny_promotion BEFORE UPDATE OF deferred ON pending
                               BEGIN SELECT RAISE(ABORT,'promotion failure'); END""")
        if worker:
            rt.start_delivery(MockBackend, budget=2)
        put(rt, 1, 4095)
        put(rt, 2)
        assert rt.health()["sync_error"] and not rt.failed
        assert rt.health()["active"] == 1 and rt.health()["deferred"] >= 5
        before = saved(rt)
    with Runtime(config) as rt:
        assert saved(rt) == before
        assert rt.store.deliver(MockBackend()) == len(before)


def test_bounded_shutdown_replay(tmp_path):
    started, finish = Event(), Event()
    receiver = MockBackend()

    class Delayed:
        def send(self, msg):
            started.set()
            finish.wait(5)
            return receiver.send(msg)

    try:
        with Runtime(cfg(tmp_path)) as rt:
            worker = rt.start_delivery(Delayed, budget=10, shutdown=.03)
            put(rt, 1)
            assert started.wait(2)
            for i in range(2, 14):
                put(rt, i)
            assert rt.health()["deferred"] >= 9
            before = saved(rt)
            start = time.monotonic()
        assert time.monotonic()-start < 1 and worker.thread.is_alive()
    finally:
        finish.set()
    worker.thread.join(2)
    with Runtime(cfg(tmp_path)) as rt:
        assert saved(rt) == before and rt.store.deliver(receiver) == len(before)
        assert len(receiver.received) == len(before)


def test_fixed_sensors_hold_incident(tmp_path):
    with Runtime(cfg(tmp_path)) as rt:
        for seq, gas in enumerate([320]*4 + [805]*3 + [4095] + [320]*5, 1):
            snap = put(rt, seq, gas, fixed=True)
        assert "TEMP_STUCK" in snap.reasons and snap.severity == Severity.CRITICAL
        assert rt.health()["deferred"] > 0


def test_gateway_v2_recording_and_disk_refusal(tmp_path, monkeypatch):
    config = cfg(tmp_path)
    a = gateway.arguments(["record-demo", "--db", str(config.database), "--record", str(tmp_path/"log"),
                           "--continuity", "--outbox-limit", "4", "--telemetry-every", "1"])
    with monkeypatch.context() as local:
        local.setattr(gateway, "disk_headroom", lambda *args: -1)
        with pytest.raises(SystemExit, match="headroom"):
            gateway.capture(a, mock=gateway.MockSerial())
    a.db = tmp_path / "allowed.sqlite"
    report = gateway.capture(a, mock=gateway.MockSerial())
    assert report["recording"] == "sealed" and report["deferred"] > 0
    assert report["capacity"]["sync_degraded"]
    gateway.checked_session(a.record)


def test_gateway_resumes_full_dead_queue_and_keeps_critical_open(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        fill(rt)
        for _ in range(4):
            row = rt.store.next_delivery(0)
            rt.store.complete_delivery(row, Ack(row[0], False, False), 0)
        before = saved(rt)
    a = gateway.arguments(["live", "--port", "MOCK", "--room", ROOM, "--optical", "falling",
                           "--db", str(config.database), "--origin", "10", "--duration", "2",
                           "--continuity", "--outbox-limit", "4", "--telemetry-every", "1"])
    mock = gateway.MockSerial()
    mock.scripts = iter([[(0, b"DATA,B1-F1-R1,5,25.0,55.0,4095,1850\n"), (2, b"end\n")]])
    report = gateway.capture(a, mock=mock)
    assert report["active"] == 1 and report["deferred"] == 4
    assert report["reconciliation_required"] and report["capacity"]["remaining_rows"] == 0
    assert "dead_rows_require_review" in report["capacity"]["warnings"]
    with Runtime(config) as rt:
        assert saved(rt)[:4] == before and rt.health()["active"] == 1


def test_promotion_bound_and_reduced_limit(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        for i in range(1, 115):
            put(rt, i)
        before = saved(rt)
    with Runtime(replace(config, outbox_limit=150)) as rt:
        assert rt.store.promote() == 64
        assert rt.health()["pending"] == 68
    with Runtime(config) as rt:
        assert rt.store.promote() == 0 and saved(rt) == before
        assert rt.store.deliver(MockBackend(), budget=500) == len(before)


def test_lost_ack_write_does_not_stop_detection(tmp_path):
    config = cfg(tmp_path)
    backend = MockBackend()
    with Runtime(config) as rt:
        rt.store.db.execute("""CREATE TEMP TRIGGER deny_delete BEFORE DELETE ON pending
                               BEGIN SELECT RAISE(ABORT,'ack failure'); END""")
        worker = rt.start_delivery(lambda: backend, budget=10)
        put(rt, 1)
        deadline = time.monotonic()+3
        while not worker.paused:
            assert time.monotonic() < deadline
            worker.poll()
            time.sleep(.005)
        assert worker.paused == "sync_storage_error"
        assert put(rt, 2, 4095).severity == Severity.CRITICAL
        original = saved(rt)
        assert len(backend.received) == 1 and rt.health()["sync_degraded"]
    with Runtime(config) as rt:
        assert saved(rt) == original
        assert rt.store.deliver(backend) == len(original) == len(backend.received)


def test_newer_database_refused_without_downgrade(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        put(rt, 1)
        before = saved(rt)
        rt.store.db.execute("PRAGMA user_version=3")
    for continuity in (True, False):
        with pytest.raises(ValueError, match="incompatible"):
            Runtime(replace(config, continuity=continuity))
    with pytest.raises(ValueError):
        migrate(config.database, tmp_path / "unused.sqlite", config.settings)
    db = sqlite3.connect(config.database)
    try:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT id,body,checksum,attempts,due,dead FROM pending").fetchall() == before
    finally:
        db.close()
