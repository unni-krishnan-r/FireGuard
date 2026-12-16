"""Explicit pytest lab for D3-T12. All database paths come from tmp_path."""
from collections import Counter
from copy import copy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest

from continuity_prototype import candidate
from offline_capacity import SOURCE, sample
from runtime_bench import sizes

from detection_engine.delivery import Ack, MockBackend, encode, envelopes, fingerprint
from detection_engine.fusion import Severity
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode


ROOM = "B1-F1-R1"


def config(folder, limit=4):
    return Config(database=folder / "continuity-lab.sqlite", telemetry_every=1,
                  outbox_limit=limit, settings=Settings(polarity=Polarity.FALLING))


def put(rt, seq, gas=320, missing=False, fixed=False):
    n = 0 if fixed else seq % 3
    fields = "nan,nan,-1,-1" if missing else f"25.{n},55.{n},{gas},{1850+n}"
    event, = decode(SOURCE, [f"DATA,{ROOM},{seq},{fields}\n".encode()])
    assert event.reading
    return rt.process(Input(SOURCE, float(2*seq), event))[0]


def fill(rt):
    for i in range(1, 5):
        put(rt, i)
    assert rt.store.promote() == 4
    assert rt.store.counts()["pending"] == 4


def rows(rt):
    return rt.store.db.execute(
        "SELECT id,body,checksum,attempts,due,dead FROM pending ORDER BY rowid").fetchall()


def digest(db, end=None):
    h = sha256()
    for row in db.execute("SELECT id,body,checksum,attempts,due,dead FROM pending "
                          "ORDER BY rowid LIMIT ?", (-1 if end is None else end,)):
        assert fingerprint(row[1]) == row[2]
        h.update(encode(row).encode())
    return h.hexdigest()


def drain_and_verify(rt, expected_count):
    # The queue begins completely occupied by the original telemetry. The
    # first receipt frees a slot for transitions. Check the entire resulting
    # order with constant-size digests instead of retaining a receiver mirror.
    expected = sha256()
    db = rt.store.db
    for key, body, checksum in db.execute(
            "SELECT id,body,checksum FROM pending ORDER BY "
            "CASE WHEN position=1 THEN -1 ELSE priority END,position"):
        assert checksum == fingerprint(body)
        expected.update(encode([key, body, checksum]).encode())
    received = sha256()

    class Sink:
        def send(self, msg):
            key = msg["idempotency_key"]
            body = encode(msg)
            received.update(encode([key, body, fingerprint(body)]).encode())
            return Ack(key, True)

    sink = Sink()
    delivered = 0
    start = time.perf_counter()
    while delivered < expected_count:
        n = rt.store.deliver(sink, budget=64)
        assert 0 < n <= 64
        delivered += n
    assert delivered == expected_count and expected.digest() == received.digest()
    assert sum(rt.store.counts().values()) == 0
    print("ordered mock receipts", delivered, "seconds", round(time.perf_counter()-start, 3),
          "digest", received.hexdigest())


def full_v1_fixture(cfg):
    # Bulk synthetic queue fixture, not a measured prior session. Build real v1
    # envelopes in sequence with the production identity function, in one commit.
    limit = cfg.outbox_limit
    item = sample("normal", 1, limit - 1)
    with Runtime(cfg) as rt:
        key = SOURCE, ROOM
        snap = rt.monitor.observe(item.event, item.at)
        advice = rt.advisor.advise(key, snap)
        state = copy(rt.monitor.rooms[key])

        def history():
            for seq in range(1, limit + 1):
                state.clock = float(2 * (seq - 1))
                reading = replace(item.event.reading, seq=seq)
                yield next(envelopes(state, snap, reading, advice, None, True))

        # Generate the initial snapshot and synthetic historical queue in order.
        # The prepared room checkpoint retains the matching final sequence.
        rt.store.commit(rt.monitor, key, history())
        assert rt.store.counts() == {"pending": limit, "dead": 0}
        return digest(rt.store.db)


@pytest.mark.parametrize("profile,limit", [("mixed", 75000), ("churn", 10000)])
def test_three_hours_full_at_start(tmp_path, profile, limit):
    cfg = config(tmp_path, limit)
    old = full_v1_fixture(cfg)
    initial = sizes(cfg.database)["main"]
    total = elapsed = peak = 0
    previous = None
    for start in (0, 2700):
        with candidate(cfg) as rt:
            if previous:
                assert digest(rt.store.db) == previous
            else:
                assert digest(rt.store.db) == old
            assert rt.store.promote() == 0
            began = time.perf_counter()
            for tick in range(start, start+2700):
                for room in (1, 2, 3):
                    item = sample(profile, room, tick)
                    reading = item.event.reading
                    if room == 1:
                        reading = replace(reading, seq=limit+tick+1)
                    rt.process(replace(item, at=item.at+2*limit,
                                       event=replace(item.event, reading=reading)))
                if tick % 100 == 0:
                    peak = max(peak, sizes(cfg.database)["-wal"])
            elapsed += time.perf_counter() - began
            assert rt.counts["commits"] == rt.counts["processed"] == 8100
            total += rt.counts["envelopes"]
            report = rt.health()
            assert report["pending"] == limit and not report["dead"]
            assert report["deferred_telemetry"] == (start+2700)*3
            assert report["deferred_transitions"] + report["deferred_telemetry"] == total
            previous = digest(rt.store.db)
            peak = max(peak, sizes(cfg.database)["-wal"])
    with candidate(cfg) as rt:
        assert digest(rt.store.db) == previous and digest(rt.store.db, limit) == old
        assert rt.health()["active"] == (3 if profile == "mixed" else 0)
        kinds, actions = Counter(), Counter()
        for body, in rt.store.db.execute("SELECT body FROM pending WHERE deferred=1"):
            msg = json.loads(body)
            kinds[msg["kind"]] += 1
            if msg["kind"] == "incident":
                actions[msg["payload"]["action"]] += 1
        assert sum(kinds.values()) == total and kinds["telemetry"] == 16200
        if profile == "mixed":
            assert all(actions[k] for k in ("open", "escalate", "close"))
        else:
            assert kinds["health"] > 15000
        print(profile, dict(limit=limit, events=total, kinds=dict(kinds), actions=dict(actions),
                            active=rt.health()["active"], seconds=round(elapsed, 3),
                            wal_sample_max=peak, original_bytes=initial,
                            final_bytes=sizes(cfg.database)["main"]))
        drain_and_verify(rt, limit + total)
    with candidate(cfg) as rt:
        assert not rows(rt) and rt.health()["active"] == (3 if profile == "mixed" else 0)


def test_critical_persists_and_recovers_in_priority_order(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        fill(rt)
        before = rows(rt)
        snap = put(rt, 5, 4095)
        assert snap.severity == Severity.CRITICAL and snap.transition.action == "open"
        assert rt.store.promote() == 0 and rows(rt)[:4] == before
        assert rt.store.counts() == dict(pending=4, dead=0, deferred_transitions=3,
                                         deferred_telemetry=1)
        all_rows = rows(rt)
    with candidate(cfg) as rt:
        assert rows(rt) == all_rows
        assert rt.monitor.rooms[SOURCE, ROOM].incident == snap.incident_id
        assert rt.monitor.tracker.histories[SOURCE, ROOM].head == 5
        backend = MockBackend()
        assert rt.store.deliver(backend, budget=1) == 1
        # Exactly one available slot and three older admitted telemetry rows.
        assert rt.store.promote() == 1
        assert rt.store.deliver(backend) == 7
        assert [m["kind"] for m in backend.received.values()] == [
            "telemetry", "incident", "severity", "health", *["telemetry"]*4]
        assert {key: encode(value) for key, value in backend.received.items()} == {
            key: body for key, body, *_ in all_rows}
        assert not rows(rt)


def test_lifecycle_and_sensor_loss_while_full(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        fill(rt)
        for seq, gas in enumerate([805]*3 + [4095] + [320]*4, 5):
            put(rt, seq, gas)
        for seq in range(13, 33):
            put(rt, seq, missing=bool(seq % 2))
        assert rt.health()["active"] == 0
        assert rt.store.promote() == 0
        messages = [json.loads(r[1]) for r in rows(rt)[4:]]
        incidents = [m["payload"] for m in messages if m["kind"] == "incident"]
        assert [p["action"] for p in incidents] == ["open", "escalate", "close"]
        assert len({p["incident_id"] for p in incidents}) == 1
        assert sum(m["kind"] == "health" for m in messages) >= 20
        assert rt.store.counts()["deferred_telemetry"] == 28
        before = rows(rt)
    with candidate(cfg) as rt:
        assert rt.health()["active"] == 0 and rows(rt) == before
        backend = MockBackend()
        assert rt.store.deliver(backend) == len(before)
        assert [m["payload"] for m in backend.received.values()
                if m["kind"] == "incident"] == incidents


def test_stuck_sensors_cannot_clear_during_deferral(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        for seq, gas in enumerate([320]*4 + [805]*3 + [4095] + [320]*5, 1):
            snap = put(rt, seq, gas, fixed=True)
            if seq == 4:
                assert rt.store.promote() == 4
        assert "TEMP_STUCK" in snap.reasons and snap.severity == Severity.CRITICAL
        assert rt.store.counts()["deferred_telemetry"] == 9
    with candidate(cfg) as rt:
        assert rt.monitor.rooms[SOURCE, ROOM].incident == snap.incident_id


def test_migration_and_dead_slot_retention(tmp_path):
    cfg = config(tmp_path)
    with Runtime(cfg) as rt:
        for i in range(1, 5):
            put(rt, i)
        head = rt.store.next_delivery(0)
        rt.store.complete_delivery(head, Ack(head[0], False, False), 0)
        second = rt.store.next_delivery(0)
        rt.store.complete_delivery(second, Ack(second[0], False), 0)
        original = rows(rt)
    with candidate(cfg) as rt:
        assert rows(rt) == original and rt.store.counts()["dead"] == 1
        put(rt, 5, 4095)
        assert rt.store.promote() == 0
        backend = MockBackend()
        assert rt.store.deliver(backend, now=0) == 0
        assert rt.store.deliver(backend, now=1) == 7
        assert rows(rt) == original[:1]
    with pytest.raises(ValueError, match="incompatible checkpoint"):
        Runtime(cfg)
    with candidate(cfg) as rt:
        assert rows(rt) == original[:1]


def test_failed_migration_preserves_v1(tmp_path):
    cfg = config(tmp_path)
    with Runtime(cfg) as rt:
        put(rt, 1)
        initial = rows(rt)
        rt.store.db.execute("""CREATE TRIGGER fail_upgrade BEFORE UPDATE ON pending
                               BEGIN SELECT RAISE(ABORT,'migration interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="migration interrupted"):
        with candidate(cfg):
            pytest.fail("failed migration should not proceed")
    with Runtime(cfg) as rt:
        assert rt.store.db.execute("PRAGMA user_version").fetchone() == (1,)
        assert len(rt.store.db.execute("PRAGMA table_info(pending)").fetchall()) == 6
        assert rows(rt) == initial


def test_no_admission_when_all_dead(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        fill(rt)
        for _ in range(4):
            row = rt.store.next_delivery(0)
            rt.store.complete_delivery(row, Ack(row[0], False, False), 0)
        dead = rows(rt)
        put(rt, 5, 4095)
        assert rt.store.deliver(MockBackend()) == 0
    with candidate(cfg) as rt:
        assert rt.health()["active"] == 1 and rt.store.promote() == 0
        assert rt.store.counts() == dict(pending=0, dead=4, deferred_transitions=3,
                                         deferred_telemetry=1)
        assert rows(rt)[:4] == dead


@pytest.mark.parametrize("boundary", ["inside_local", "after_local", "after_promotion"])
def test_interrupted_writer(tmp_path, boundary):
    # Only the disposable child exits abruptly. The parent reopens its WAL.
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        fill(rt)
        before = rows(rt)
    program = """
import os, sys
from pathlib import Path
from check_continuity import config, candidate, put, MockBackend
with candidate(config(Path(sys.argv[1]))) as rt:
    if sys.argv[2] == 'inside_local':
        def stop(sql):
            if sql.startswith('INSERT OR REPLACE INTO rooms'):
                os._exit(73)
        rt.store.db.set_trace_callback(stop)
    put(rt, 5, 4095)
    if sys.argv[2] == 'after_promotion':
        assert rt.store.deliver(MockBackend(), budget=1) == 1
        assert rt.store.promote() == 1
    os._exit(74)
"""
    child = subprocess.run([sys.executable, "-B", "-c", program, str(tmp_path), boundary],
                           cwd=Path(__file__).parent, timeout=20)
    assert child.returncode == (73 if boundary == "inside_local" else 74)
    with candidate(cfg) as rt:
        assert rt.store.db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        report = rt.health()
        if boundary == "inside_local":
            assert rows(rt) == before and not report["active"]
        else:
            assert report["active"] == 1 and report["pending"] == 4
            assert report["deferred_telemetry"] == 1
            assert report["deferred_transitions"] == (2 if boundary == "after_promotion" else 3)
            assert rt.store.deliver(MockBackend()) == (7 if boundary == "after_promotion" else 8)


def test_duplicate_conflict_and_rollback(tmp_path):
    with candidate(config(tmp_path)) as rt:
        fill(rt)
        put(rt, 5, 4095)
        original = rows(rt)
        pair = SOURCE, ROOM
        identical = [json.loads(row[1]) for row in original]
        rt.store.commit(rt.monitor, pair, identical)
        assert rows(rt) == original
        changed = json.loads(original[4][1])
        changed["payload"]["fields"]["mq2_adc"]["value"] = 320
        with pytest.raises(ValueError, match="conflicting local event"):
            rt.store.commit(rt.monitor, pair, [changed])
        assert rows(rt) == original and not rt.store.db.in_transaction


def test_wrong_ack_lost_reply_and_c01(tmp_path):
    cfg = config(tmp_path)
    backend = MockBackend()
    with candidate(cfg) as rt:
        fill(rt)
        put(rt, 5, 4095)
        head = rt.store.next_delivery(0)
        assert backend.send(json.loads(head[1])).accepted
        before = rows(rt)
        assert rt.store.complete_delivery(head, Ack("wrong", True), 0) == (False, False)
        assert rows(rt)[0][:3] == before[0][:3]
        assert rt.store.promote() == 0
    with candidate(cfg) as rt:
        assert rt.store.deliver(backend, now=1, budget=1) == 1
        assert len(backend.received) == 1
        selected = rt.store.next_delivery(1)
        msg = json.loads(selected[1])
        assert msg["kind"] == "incident"
        other = json.loads(selected[1])
        other["payload"]["advisory"]["score"] = .25
        assert backend.send(other).accepted
        assert rt.store.deliver(backend, now=1, budget=1) == 0
        assert backend.received[selected[0]] == other
        assert rt.store.counts()["dead"] == 1
        assert rt.store.deliver(backend, now=1) == 6
        assert rows(rt)[0][:3] == selected[:3] and rows(rt)[0][-1] == 1
        assert len(backend.received) == len(before)


def test_failed_promotion_does_not_rollback_room(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        snap = put(rt, 1, 4095)
        before = rows(rt)
        rt.store.db.execute("""CREATE TEMP TRIGGER abort_admission BEFORE UPDATE OF deferred ON pending
                               WHEN NEW.priority=1 BEGIN SELECT RAISE(ABORT,'injected'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="injected"):
            rt.store.promote()
        assert rt.store.counts()["pending"] == 0
    with candidate(cfg) as rt:
        assert rt.monitor.rooms[SOURCE, ROOM].incident == snap.incident_id
        assert rows(rt) == before and rt.store.promote() == 4


def test_sqlite_full_on_critical_commit(tmp_path):
    cfg = config(tmp_path)
    with candidate(cfg) as rt:
        fill(rt)
        db = rt.store.db
        before = rows(rt)
        # Cap only this disposable database. A test trigger requests extra
        # pages after the envelope inserts. Never consume actual free disk.
        db.execute("CREATE TABLE test_pressure(data BLOB)")
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        assert db.execute(f"PRAGMA max_page_count={pages}").fetchone()[0] == pages
        db.execute("""CREATE TEMP TRIGGER exhaust BEFORE INSERT ON rooms
                      BEGIN INSERT INTO test_pressure VALUES(zeroblob(262144)); END""")
        with pytest.raises(sqlite3.OperationalError) as failure:
            put(rt, 5, 4095)
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_FULL
        assert rt.failure == "persistence_error" and not db.in_transaction
        assert rows(rt) == before
        with pytest.raises(RuntimeError):
            put(rt, 6)
    with candidate(cfg) as rt:
        assert rows(rt) == before and rt.health()["active"] == 0
        assert rt.monitor.tracker.histories[SOURCE, ROOM].head == 4
        assert put(rt, 5, 4095).severity == Severity.CRITICAL


def test_original_background_owner_drains_deferred_rows(tmp_path):
    cfg = config(tmp_path)
    backend = MockBackend()
    with candidate(cfg) as rt:
        fill(rt)
        put(rt, 5, 4095)
        initial = rows(rt)
        worker = rt.start_delivery(lambda: backend, budget=2, rate=100)
        deadline = time.monotonic() + 5
        while not worker.paused:
            assert time.monotonic() < deadline
            worker.poll()
            time.sleep(.005)
        assert worker.paused == "budget_exhausted" and len(rows(rt)) == 6
    with candidate(cfg) as rt:
        assert rt.store.deliver(backend) == 6
        assert not rows(rt)
        assert {key: encode(m) for key, m in backend.received.items()} == {
            key: body for key, body, *_ in initial}
