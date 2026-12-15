"""Local runtime faults only. All stores are disposable pytest paths."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter
from unittest.mock import Mock

import pytest

from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend, encode, fingerprint
from detection_engine.fusion import Health, Severity
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode

SRC = Source("private-test", True)
ROOM = "B1-F1-R1"
KEY = SRC, ROOM


@pytest.fixture
def cfg(tmp_path):
    return Config(database=tmp_path/"state.sqlite", settings=Settings(polarity=Polarity.FALLING))


def row(seq, gas=320, temp=25, room=ROOM, source=SRC):
    wire = f"DATA,{room},{seq},{temp:.1f},{55+seq%2:.1f},{gas},{1850+seq%2}\n"
    event, = decode(source, [wire.encode()])
    return Input(source, seq*2, event)


def pending(rt):
    return rt.store.db.execute("SELECT id,body,attempts,due,dead FROM pending ORDER BY rowid").fetchall()


def test_second_owner_cannot_overwrite_incident(cfg):
    with Runtime(cfg) as first:
        snap, _ = first.process(row(1, 2500))
        start = perf_counter()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with Runtime(cfg):
                pytest.fail("second writer opened stale monitor")
        assert .15 < perf_counter()-start < 3
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[KEY].incident == snap.incident_id


def test_source_exception_drains_accepted_prefix(cfg):
    def broken():
        yield row(1, 2300)
        raise OSError("private source detail")
    with pytest.raises(OSError), Runtime(cfg) as rt:
        rt.consume(broken())
    assert rt.closed and rt.failed
    with Runtime(cfg) as rt:
        assert rt.health()["active"] == 1


def test_interrupt_inside_commit_stops_before_later_rows(cfg, monkeypatch):
    with pytest.raises(KeyboardInterrupt), Runtime(cfg) as rt:
        original = rt.store.commit
        attempts = []

        def interrupt(*args):
            attempts.append(1)
            if len(attempts) == 1:
                raise KeyboardInterrupt
            original(*args)

        monkeypatch.setattr(rt.store, "commit", interrupt)
        rt.consume([row(1, 2200), row(2)])
    assert len(attempts) == 1 and rt.failed
    with Runtime(cfg) as rt:
        assert rt.health()["rooms"] == 0 and not pending(rt)


def test_keyboard_interrupt_between_samples_flushes(cfg):
    with pytest.raises(KeyboardInterrupt), Runtime(cfg) as rt:
        rt.submit(row(1, 2300))
        raise KeyboardInterrupt
    with Runtime(cfg) as rt:
        assert rt.health()["active"] == 1


@pytest.mark.parametrize("mutation", [
    {"incident": "bad"}, {"incident": 123}, {"clock": True}, {"start": False},
    {"missing": [1]}, {"seen": [1, 1]}, {"head": None}, {"severity": "NORMAL"},
    {"health": "broken"}, {"last": None}, {"version": 999},
])
def test_reject_semantically_corrupt_state(cfg, mutation):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2300))
    with closing(sqlite3.connect(cfg.database)) as db, db:
        state = json.loads(db.execute("SELECT body FROM rooms").fetchone()[0])
        body = encode(state | mutation)
        db.execute("UPDATE rooms SET body=?,checksum=?", (body, fingerprint(body)))
    with pytest.raises(ValueError):
        with Runtime(cfg):
            pass
    with closing(sqlite3.connect(cfg.database)) as db:
        assert db.execute("SELECT body FROM rooms").fetchone()[0] == body


@pytest.mark.parametrize("sql", ["attempts=-1", "due='never'", "dead=2", "dead=NULL"])
def test_retry_metadata_corruption(cfg, sql):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2300))
    with closing(sqlite3.connect(cfg.database)) as db, db:
        db.execute("UPDATE pending SET " + sql)
    with pytest.raises(ValueError):
        with Runtime(cfg):
            pass


@pytest.mark.parametrize("bad", [None, "invalid", Ack("wrong", True), RuntimeError("private"),
                                 lambda k: Ack(k, True, 0), lambda k: Ack(k, False, None)])
def test_bad_ack_keeps_head_live(cfg, bad, caplog):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2300))
        before = pending(rt)
        backend = Mock()
        if isinstance(bad, Exception):
            backend.send.side_effect = bad
        else:
            backend.send.return_value = bad(before[0][0]) if callable(bad) else bad
        assert rt.store.deliver(backend, now=1) == 0
        after = pending(rt)
        assert after[0] == (*before[0][:2], 1, 2, 0) and after[1:] == before[1:]
        assert rt.store.deliver(MockBackend(), now=1.9) == 0
        assert rt.store.deliver(MockBackend(), now=2) == len(before)
        assert "private" not in caplog.text


def test_collision_requires_identical_body(cfg):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2300))
        before = pending(rt)
        msg = json.loads(before[0][1])
        rt.store.commit(rt.monitor, KEY, [msg])
        with pytest.raises(ValueError):
            rt.store.commit(rt.monitor, KEY, [dict(msg, room="B1-F1-R2")])
        assert pending(rt) == before


@pytest.mark.parametrize("options", [
    dict(database=Path(".")), dict(model=Path("x"), database=Path("x")),
    dict(settings=Settings(capacity=10**9)), dict(settings=Settings(window_count=10**9)),
    dict(telemetry_every=True), dict(timeout=float("nan")),
])
def test_invalid_options(options):
    with pytest.raises(ValueError):
        Config(**options)


def test_wal_storage_fault_rollback_and_replay(cfg):
    with Runtime(cfg) as rt:
        opened, _ = rt.process(row(1, 2300))
        before = pending(rt)
        db = rt.store.db
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA synchronous").fetchone() == (2,)
        db.execute("PRAGMA query_only=ON")
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            rt.process(row(2))
        assert rt.health()["reason"] == "persistence_error" and not db.in_transaction
        with pytest.raises(RuntimeError):
            rt.submit(row(3))
    with Runtime(cfg) as rt:
        assert pending(rt) == before
        assert rt.monitor.tracker.histories[KEY].head == 1
        assert rt.process(row(2))[0].incident_id == opened.incident_id


def test_simulated_full_only_in_disposable_store(cfg):
    # Force SQLITE_FULL using an isolated page limit, without filling the disk.
    with Runtime(replace(cfg, telemetry_every=1)) as rt:
        rt.process(row(1, 2500))
        db = rt.store.db
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={pages}")
        with pytest.raises(sqlite3.OperationalError) as err:
            for i in range(2, 100):
                previous = pending(rt)
                rt.process(row(i, 2400))
        assert err.value.sqlite_errorcode == sqlite3.SQLITE_FULL
        assert not db.in_transaction and rt.health()["status"] == "failed"
    with Runtime(cfg) as rt:
        assert rt.monitor.tracker.histories[KEY].head == i-1
        assert pending(rt) == previous
        assert rt.monitor.rooms[KEY].severity == Severity.CRITICAL


def test_ack_write_failure_requires_reconciliation(cfg):
    receiver = MockBackend()
    with Runtime(cfg) as rt:
        rt.process(row(1, 2300))
        before = pending(rt)
        rt.store.db.execute("PRAGMA query_only=ON")
        with pytest.raises(sqlite3.OperationalError):
            rt.store.deliver(receiver)
        assert rt.health()["reason"] == "outbox_storage"
        assert list(receiver.received) == [before[0][0]]
    with Runtime(cfg) as rt:
        assert pending(rt) == before
        assert rt.store.deliver(receiver) == len(before)
        assert list(receiver.received) == [r[0] for r in before]


def test_terminal_retention_slow_ack_and_order(cfg):
    from time import sleep
    seen = []

    def send(msg):
        sleep(.005)
        seen.append(msg["idempotency_key"])
        return Ack(seen[-1], len(seen) != 1, False)

    adapter = Mock()
    adapter.send.side_effect = send
    with Runtime(cfg) as rt:
        rt.process(row(1, 4095))
        keys = [r[0] for r in pending(rt)]
        start = perf_counter()
        assert rt.store.deliver(adapter, budget=2) == 1
        assert perf_counter()-start >= .009
        assert seen == keys[:2] and rt.health()["delivery"]["terminal"] == 1
    with Runtime(cfg) as rt:
        assert rt.store.deliver(adapter) == 1
        assert seen == keys and rt.store.counts() == {"pending": 0, "dead": 1}
        assert pending(rt)[0][0] == keys[0]


def test_no_room_eviction_or_cross_talk(cfg):
    cfg = replace(cfg, settings=replace(cfg.settings, capacity=3))
    with Runtime(cfg) as rt:
        active = rt.process(row(1, 4095))[0].incident_id
        for i in range(1, 180):
            rt.process(row(i, room="B1-F1-R2"))
            rt.process(row(i, source=Source("other", True)))
        assert rt.monitor.rooms[KEY].incident == active
        assert len(rt.monitor.rooms) == len(rt.monitor.tracker.histories) == len(rt.advisor.streaks) == 3
        for state in rt.monitor.rooms.values():
            assert len(state.baseline.samples) <= cfg.settings.baseline_count
            assert all(len(ch.points) <= cfg.settings.window_count for ch in state.window.channels.values())
        assert all(len(h.seen | h.missing) <= 65 for h in rt.monitor.tracker.histories.values())
        with pytest.raises(OverflowError):
            rt.process(row(1, room="B1-F1-R3"))
        assert rt.health()["reason"] == "room_capacity"
        for i in range(4, 60):
            with pytest.raises(RuntimeError):
                rt.process(row(1, room=f"B1-F1-R{i}"))
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[KEY].incident == active
        assert rt.health()["rooms"] == 3 and rt.health()["active"] == 1


def test_legacy_checkpoint_index_and_repeated_shutdown(cfg):
    with Runtime(cfg) as rt:
        snap, _ = rt.process(row(1, 2300))
        before = pending(rt)
        rt.store.db.execute("DROP INDEX pending_status")
    for _ in range(8):
        with Runtime(cfg) as rt:
            assert rt.monitor.rooms[KEY].incident == snap.incident_id and pending(rt) == before
            plan = rt.store.db.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM pending WHERE dead=0 ORDER BY rowid LIMIT 1")
            assert "pending_status" in plan.fetchone()[3]
        with pytest.raises(sqlite3.ProgrammingError):
            rt.store.db.execute("SELECT 1")
        assert rt.health()["status"] == "closed"


def test_serial_reconnect_empty_read_and_cleanup(cfg, monkeypatch):
    from unittest.mock import MagicMock
    from detection_engine import sources
    delays = []
    monkeypatch.setattr(sources.time, "sleep", delays.append)
    devices = [MagicMock(), MagicMock()]
    for dev in devices:
        dev.__enter__.return_value = dev
    devices[0].read.side_effect = [b"", b"DATA,partial", OSError("private")]
    devices[1].read.side_effect = [b"DATA,B1-F1-R1,1,65.0,55.0,340,1800\n", OSError()]
    with Runtime(replace(cfg, retries=1)) as rt:
        rt.consume_serial("MOCK", SRC, (ROOM,), opener=Mock(side_effect=devices))
        assert rt.health()["source_state"] == "exhausted"
        assert rt.counts["disconnect"] == 2 and rt.counts["malformed"] == 1
        assert rt.health()["active"] == 1
    assert len(delays) == 2 and 0 < delays[0] <= .05 and delays[1] == .5
    for dev in devices:
        dev.__exit__.assert_called_once()


def test_clean_warning_escalation_and_fresh_recovery(cfg):
    with Runtime(cfg) as rt:
        for i in range(1, 4):
            opening, _ = rt.process(row(i, 910, 44))
        assert opening.severity == Severity.WARNING
        before = pending(rt)
    with Runtime(cfg) as rt:
        assert pending(rt) == before
        assert rt.monitor.rooms[KEY].severity == Severity.WARNING
        escalated, _ = rt.process(row(4, 2400))
        assert escalated.transition.action == "escalate"
        assert escalated.incident_id == opening.incident_id
        for i in range(5, 8):
            assert rt.process(row(i))[0].incident_id
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[KEY].clear_count == 0
        for i in range(8, 11):
            assert rt.process(row(i))[0].incident_id == opening.incident_id
        assert rt.process(row(11))[0].transition.action == "close"
        incidents = [json.loads(p[1])["payload"] for p in pending(rt)
                     if json.loads(p[1])["kind"] == "incident"]
        assert [r["action"] for r in incidents] == ["open", "escalate", "close"]
        assert {r["incident_id"] for r in incidents} == {opening.incident_id}


def crash_child(path, phase):
    # Deliberately exit just this disposable subprocess. No Python cleanup.
    import os
    cfg = Config(database=path, settings=Settings(polarity=Polarity.FALLING))
    with Runtime(cfg) as rt:
        if phase in ("during_write", "during_ack"):
            statement = "INSERT INTO pending" if phase == "during_write" else "COMMIT"

            def cut(sql):
                if sql.startswith(statement):
                    os._exit(73)

            rt.store.db.set_trace_callback(cut)
        if phase in ("during_ack", "after_send"):
            adapter = Mock()
            if phase == "after_send":
                adapter.send.side_effect = lambda _: os._exit(73)
            else:
                adapter.send.side_effect = lambda msg: Ack(msg["idempotency_key"], True)
            rt.store.deliver(adapter, budget=1)
        elif phase == "offline":
            rt.process(Input(SRC, 40, silent_room=ROOM))
            os._exit(73)
        elif phase == "normal":
            for i in range(1, 22):
                rt.process(row(i, 320+i%2, 25+i%2))
            assert rt.monitor.rooms[KEY].severity == Severity.NORMAL
            os._exit(73)
        else:
            rt.process(row(2, 4095))
            if phase == "after_commit":
                os._exit(73)
    raise AssertionError("crash point was not reached")


@pytest.mark.parametrize("phase", ["normal", "during_write", "after_commit", "offline",
                                   "after_send", "during_ack"])
def test_abrupt_process_exit(cfg, phase):
    if phase != "normal":
        with Runtime(cfg) as rt:
            rt.process(row(1, 2300))
            before = pending(rt)
            incident = rt.monitor.rooms[KEY].incident
    child = subprocess.run([sys.executable, __file__, str(cfg.database), phase],
                           capture_output=True, timeout=20)
    assert child.returncode == 73, child.stderr
    with Runtime(cfg) as rt:
        state = rt.monitor.rooms[KEY]
        head = rt.monitor.tracker.histories[KEY].head
        assert not state.baseline.ready and state.clear_count == 0
        if phase == "normal":
            assert head == 21 and state.severity == Severity.UNKNOWN
            return
        assert state.incident == incident and state.severity == Severity.CRITICAL
        if phase == "after_commit":
            assert head == 2 and pending(rt)[:len(before)] == before and len(pending(rt)) > len(before)
        elif phase == "offline":
            assert state.health == Health.OFFLINE
            assert rt.process(row(21, -1, float("nan")))[0].incident_id == incident
        else:
            assert head == 1 and pending(rt) == before
        receiver = MockBackend()
        count = len(pending(rt))
        assert rt.store.deliver(receiver) == len(receiver.received) == count
        assert rt.process(row(1, 2300)) is None and pending(rt) == []


@pytest.mark.parametrize("at", [True, -1, float("inf"), float("nan")])
def test_bad_clock_cannot_poison_reopen(cfg, at):
    with Runtime(cfg) as rt:
        opening, _ = rt.process(row(0, 2300))
        with pytest.raises(ValueError):
            rt.process(replace(row(1), at=at))
    with Runtime(cfg) as rt:
        assert rt.monitor.rooms[KEY].incident == opening.incident_id


def test_pending_envelope_corruption_and_init_cleanup(cfg):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2400))
    with closing(sqlite3.connect(cfg.database)) as db, db:
        key, raw = db.execute("SELECT id,body FROM pending ORDER BY rowid LIMIT 1").fetchone()
        msg = json.loads(raw)
        msg["payload"]["incident_id"] = "broken"
        altered = encode(msg)
        db.execute("UPDATE pending SET body=?,checksum=? WHERE id=?", (altered, fingerprint(altered), key))
    with pytest.raises(ValueError):
        Runtime(cfg)
    # Opening EXCLUSIVE after startup failed proves that its lock was released.
    with closing(sqlite3.connect(cfg.database, timeout=0)) as db, db:
        db.execute("BEGIN EXCLUSIVE")
        assert db.execute("SELECT count(*) FROM pending").fetchone()[0] == 2


def test_missing_field_rejected(cfg):
    with Runtime(cfg) as rt:
        rt.process(row(1, 2600))
    with closing(sqlite3.connect(cfg.database)) as db, db:
        state = json.loads(db.execute("SELECT body FROM rooms").fetchone()[0])
        del state["incident"]
        raw = encode(state)
        db.execute("UPDATE rooms SET body=?, checksum=?", (raw, fingerprint(raw)))
    with pytest.raises(ValueError):
        Runtime(cfg)


def test_prolonged_delivery_failure_with_restart(cfg):
    receiver = MockBackend(failures=3)
    with Runtime(cfg) as rt:
        rt.process(row(1, 4095))
        first = pending(rt)
        for t in (0, 1, 3):
            assert rt.store.deliver(receiver, now=t) == 0
        assert rt.health()["delivery"]["failures"] == 3
    with Runtime(cfg) as rt:
        assert rt.store.deliver(receiver, now=6) == 0
        assert rt.store.deliver(receiver, now=7) == len(first)
        assert list(receiver.received) == [r[0] for r in first]
        assert rt.health()["active"] == 1 and rt.health()["delivery"]["retries"] == 1


def test_producer_cleanup_on_capacity_failure(cfg):
    closed = []

    def producer():
        try:
            yield row(1, 4095)
            yield row(1, room="B1-F1-R2")
        finally:
            closed.append(True)

    with Runtime(replace(cfg, settings=replace(cfg.settings, capacity=1))) as rt:
        with pytest.raises(OverflowError):
            rt.consume(producer(), immediate=True)
        assert len(rt.queue) == 1 and closed == [True]


if __name__ == "__main__":
    crash_child(Path(sys.argv[1]), sys.argv[2])
