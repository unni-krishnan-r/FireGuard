"""D3-T03 offline design probes. Test implementation only, no production backend.

Inputs are trusted, prevalidated review vectors, not a published wire format.
Batch A's test_observed_same_coordinate_changed_content reproduces the v1 defect.
"""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from detection_engine.contract import Kind, Source
from detection_engine.delivery import Ack
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.stream import decode


V = json.loads((Path(__file__).parent / "fixtures/day3_identity.json").read_bytes())
BASE = V["event"]
IDENTITY = ("profile", "lane", "site", "gateway", "node", "room", "assignment",
            "session", "kind", "coordinate")


def canonical(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def key_for(m):
    return sha256(canonical([m[k] for k in IDENTITY])).hexdigest()


def vector(**changes):
    m = dict(BASE, **changes)
    return dict(m, idempotency_key=key_for(m))


@pytest.fixture
def reopen(tmp_path):
    connections = []

    def connect():
        db = sqlite3.connect(tmp_path / "reference-only.sqlite")
        connections.append(db)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS receipt(k TEXT PRIMARY KEY, body BLOB);
            CREATE TABLE IF NOT EXISTS effect(k TEXT);
            CREATE TABLE IF NOT EXISTS conflict(k TEXT, body BLOB, PRIMARY KEY(k, body));
            CREATE TABLE IF NOT EXISTS progress(id TEXT PRIMARY KEY, n INTEGER, action TEXT);
        """)
        return db

    yield connect
    for db in connections:
        db.close()


def receive(db, msg, *, lane="lab", legacy=False):
    """Test-only receiver. Legacy mode is restricted to the synthetic v1 test below."""
    key = msg["idempotency_key"]
    reject = Ack(key, False, False)
    retry = Ack(key, False, True)
    if legacy:
        if (msg["schema"] != "fireguard.proposal.v1" or msg["kind"] != "telemetry"
                or msg["synthetic"] is not True or lane != "lab"
                or not msg["notice"].startswith("SYNTHETIC /")):
            return reject
    elif (lane not in {"lab", "replay"} or msg["lane"] != lane or key != key_for(msg)
          or (lane == "lab" and msg["synthetic"] is not True)):
        return reject
    body = canonical(msg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT body FROM receipt WHERE k=?", (key,)).fetchone()
            if prior:
                if prior[0] != body:
                    db.execute("INSERT OR IGNORE INTO conflict VALUES (?,?)", (key, body))
                    return reject
            else:
                if msg["kind"] == "incident":
                    p = msg["payload"]
                    case, n, action = p["incident_id"], p["ordinal"], p["action"]
                    last, state = db.execute("SELECT n,action FROM progress WHERE id=?",
                                             (case,)).fetchone() or (0, None)
                    if n > last + 1:
                        return retry
                    if n <= last or state == "close" or (action == "open") != (last == 0):
                        return reject
                    db.execute("INSERT OR REPLACE INTO progress VALUES (?,?,?)", (case, n, action))
                db.execute("INSERT INTO receipt VALUES (?,?)", (key, body))
                db.execute("INSERT INTO effect VALUES (?)", (key,))
    except sqlite3.Error:
        return retry
    return Ack(key, True, False)  # Only after the transaction exits successfully.


def counts(db):
    return db.execute("""SELECT (SELECT count(*) FROM receipt), (SELECT count(*) FROM effect),
                        (SELECT count(*) FROM conflict)""").fetchone()


def test_proposed_key_and_reordered_retry(reopen):
    db = reopen()
    assert key_for(BASE) == BASE["idempotency_key"]
    assert receive(db, BASE).accepted
    reordered = dict(reversed(list(BASE.items())))
    reordered["payload"] = dict(reversed(list(BASE["payload"].items())))
    assert receive(db, reordered).accepted
    assert counts(db) == (1, 1, 0)


def test_proposed_conflict_after_ack_loss(reopen):
    db = reopen()
    receive(db, BASE)  # Simulate lost response after commit.
    db.close()
    db = reopen()
    changed = vector(payload=V["changed"])
    assert changed["idempotency_key"] == BASE["idempotency_key"]
    for _ in range(2):
        assert receive(db, changed) == Ack(BASE["idempotency_key"], False, False)
    assert receive(db, BASE).accepted
    assert counts(db) == (1, 1, 1)
    assert db.execute("SELECT body FROM receipt").fetchone()[0] == canonical(BASE)
    assert db.execute("SELECT body FROM conflict").fetchone()[0] == canonical(changed)


@pytest.mark.parametrize("change", [
    {"session": V["next_session"]}, {"coordinate": [1, 7]}, {"node": "node-b"},
    {"gateway": "gw-b"}, {"assignment": 4}, {"room": "B1-F2-R101"}, {"site": "site-b"},
])
def test_proposed_distinct_coordinates(reopen, change):
    db = reopen()
    assert receive(db, BASE).accepted
    assert receive(db, vector(**change)).accepted
    assert counts(db) == (2, 2, 0)


def test_proposed_wrap_then_reboot(reopen):
    db = reopen()
    for m in (vector(coordinate=[0, 0]), vector(coordinate=[0, 4294967295]),
              vector(coordinate=[1, 0]), vector(session=V["next_session"], coordinate=[0, 0])):
        assert receive(db, m).accepted
    assert counts(db) == (4, 4, 0)


@pytest.mark.parametrize("synthetic", [True, False])
def test_proposed_isolated_replay(reopen, synthetic):
    db = reopen()
    replay = vector(lane="replay", synthetic=synthetic)
    assert replay["idempotency_key"] != BASE["idempotency_key"]
    assert not receive(db, replay).accepted
    assert not receive(db, BASE, lane="replay").accepted
    assert not receive(db, replay, lane="live").accepted
    assert counts(db) == (0, 0, 0)
    assert receive(db, replay, lane="replay").accepted


def test_proposed_storage_failure_rolls_back(reopen):
    db = reopen()
    db.execute("""CREATE TEMP TRIGGER fault BEFORE INSERT ON effect BEGIN
                  SELECT RAISE(ABORT, 'simulated effect failure'); END""")
    assert receive(db, BASE) == Ack(BASE["idempotency_key"], False, True)
    db.close()
    db = reopen()
    assert counts(db) == (0, 0, 0)
    assert receive(db, BASE).accepted and counts(db) == (1, 1, 0)


def test_proposed_commit_failure_never_acks(reopen):
    db = reopen()
    # Defer a foreign key fault until COMMIT, after the effect insert succeeds.
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE dependency(id INTEGER PRIMARY KEY);
        CREATE TABLE deferred(id INTEGER REFERENCES dependency(id) DEFERRABLE INITIALLY DEFERRED);
        CREATE TRIGGER fail_commit AFTER INSERT ON effect BEGIN
            INSERT INTO deferred VALUES (1);
        END;
    """)
    assert receive(db, BASE) == Ack(BASE["idempotency_key"], False, True)
    assert not db.in_transaction and counts(db) == (0, 0, 0)
    with db:
        db.execute("INSERT INTO dependency VALUES (1)")
    assert receive(db, BASE).accepted and counts(db) == (1, 1, 0)


def test_proposed_changed_session_requires_new_identity(reopen):
    db = reopen()
    forged = dict(BASE, session=V["next_session"])
    assert receive(db, forged) == Ack(BASE["idempotency_key"], False, False)
    assert counts(db) == (0, 0, 0)


def test_proposed_incident_order_across_restart(reopen):
    db = reopen()
    opening, escalation, closing = [
        vector(kind="incident", coordinate=f"transition-{p['ordinal']}", payload=p,
               session=BASE["session"] if p["ordinal"] == 1 else V["next_session"])
        for p in V["transitions"]
    ]
    gap = Ack(closing["idempotency_key"], False, True)
    assert receive(db, closing) == gap
    assert receive(db, opening).accepted
    db.close()
    db = reopen()
    assert receive(db, closing) == gap
    assert receive(db, escalation).accepted and receive(db, closing).accepted
    assert receive(db, opening).accepted  # Old exact retry cannot reopen.
    assert not receive(db, vector(kind="incident", coordinate="other",
                                  payload=opening["payload"])).accepted
    assert counts(db) == (3, 3, 0)
    assert db.execute("SELECT * FROM progress").fetchall() == [("case-a", 3, "close")]


def enqueue(cfg, gas):
    source = Source("batch-b-lab", True)
    wire = f"DATA,B1-F1-R101,7,25.0,55.0,{gas},1850\n"
    event, = decode(source, [wire.encode()])
    with Runtime(cfg) as rt:
        rt.process(Input(source, 2.0, event))
        return rt.store.db.execute("SELECT id,body,checksum FROM pending ORDER BY rowid LIMIT 1").fetchone()


class LegacyTestAdapter:
    """Test-only adapter for pre-existing v1 outboxes, no network or rekeying."""
    def __init__(self, db, fault=None):
        self.db, self.fault = db, fault

    def send(self, msg):
        ack = receive(self.db, msg, legacy=True)
        if self.fault == "timeout":
            raise TimeoutError
        if self.fault == "wrong":
            return Ack("wrong", True)
        return ack


def test_existing_v1_pending_conflict_aborts_without_replacement(tmp_path):
    cfg = Config(database=tmp_path / "sender.sqlite", telemetry_every=1)
    row = enqueue(cfg, 4095)
    msg = json.loads(row[1])
    msg["payload"]["fields"]["mq2_adc"]["value"] = 320
    with Runtime(cfg) as rt:
        room, = rt.monitor.rooms
        with pytest.raises(ValueError, match="conflicting outbox event"):
            rt.store.commit(rt.monitor, room, [msg])
    with Runtime(cfg) as rt:
        assert rt.store.db.execute("SELECT id,body,checksum FROM pending WHERE id=?",
                                   (row[0],)).fetchone() == row


@pytest.mark.parametrize("fault", ["timeout", "wrong"])
def test_v1_retry_preserves_pending_bytes_and_one_effect(tmp_path, reopen, fault):
    cfg = Config(database=tmp_path / "sender.sqlite", telemetry_every=1)
    row = enqueue(cfg, 4095)
    db = reopen()
    with Runtime(cfg) as rt:
        assert rt.store.deliver(LegacyTestAdapter(db, fault), now=0, budget=1) == 0
    db.close()
    db = reopen()
    with Runtime(cfg) as rt:
        assert rt.store.db.execute("SELECT id,body,checksum,attempts,due,dead FROM pending WHERE id=?",
                                   (row[0],)).fetchone() == (*row, 1, 1, 0)
        assert rt.store.deliver(LegacyTestAdapter(db), now=1, budget=1) == 1
        assert not rt.store.db.execute("SELECT 1 FROM pending WHERE id=?", (row[0],)).fetchone()
    assert counts(db) == (1, 1, 0)


def test_v1_conflict_retained_for_reconciliation(tmp_path, reopen):
    db = reopen()
    for i, gas in enumerate((4095, 320)):
        cfg = Config(database=tmp_path / f"sender-{i}.sqlite", telemetry_every=1)
        row = enqueue(cfg, gas)
        with Runtime(cfg) as rt:
            assert rt.store.deliver(LegacyTestAdapter(db), now=0, budget=1) == 1 - i
    with Runtime(cfg) as rt:
        assert rt.store.db.execute("SELECT id,body,checksum FROM pending WHERE dead=1").fetchall() == [row]
    assert counts(db) == (1, 1, 1)


def test_proposed_diagnostic_never_yields_reading():
    event, = decode(Source("test-diagnostic", True), [(V["diagnostic"] + "\n").encode()])
    assert event.kind == Kind.DIAGNOSTIC and event.reading is None
