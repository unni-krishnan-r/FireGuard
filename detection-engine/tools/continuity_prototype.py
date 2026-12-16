"""D3-T12 lab only. Never point this experiment at a real checkpoint."""
from contextlib import contextmanager
import json
import sqlite3
from unittest.mock import patch

from detection_engine import delivery, runtime
from detection_engine.delivery import Store, _checked, encode, fingerprint


def priority(msg):
    return int(msg["kind"] == "telemetry")


def migrate(db):
    """Only for v1 fixtures already verified by Store, under its exclusive lock."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ALTER TABLE pending ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
        db.execute("ALTER TABLE pending ADD COLUMN priority INTEGER NOT NULL DEFAULT 0 "
                   "CHECK(priority IN (0,1))")
        db.execute("ALTER TABLE pending ADD COLUMN deferred INTEGER NOT NULL DEFAULT 0 "
                   "CHECK(deferred IN (0,1) AND (deferred=0 OR (dead=0 AND attempts=0 AND due=0)))")
        db.execute("UPDATE pending SET position=rowid, priority=(json_extract(body,'$.kind')='telemetry')")
        db.execute("CREATE UNIQUE INDEX resident_position ON pending(position)")
        db.execute("CREATE INDEX for_promotion ON pending(deferred,priority,position)")
        db.execute("CREATE INDEX for_delivery ON pending(deferred,dead,priority,position)")
        db.execute("PRAGMA user_version=2")


class CandidateStore(Store):
    def __init__(self, path, monitor, limit):
        # The scoped override exercises the original restore validator on the test
        # schema without changing the production version or accepting other versions.
        with patch.object(delivery, "STORE", 2):
            super().__init__(path, monitor, limit)
        try:
            for pos, lane, body, deferred, attempts, due, dead in self.db.execute(
                    "SELECT position,priority,body,deferred,attempts,due,dead FROM pending"):
                if (type(pos) is not int or pos < 1 or lane != priority(json.loads(body))
                        or deferred not in (0, 1) or deferred and (attempts or due or dead)):
                    raise ValueError("invalid admission metadata")
        except BaseException:
            self.close()
            raise

    def commit(self, monitor, key, messages):
        # L. Stage events first. The original room-only commit ends this SAME
        # transaction. No capacity check can undo this local decision.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for msg in messages:
                body = encode(msg)
                event = msg["idempotency_key"]
                digest = fingerprint(body)
                added = self.db.execute(
                    "INSERT INTO pending(id,body,checksum,position,priority,deferred) "
                    "VALUES(?,?,?,(SELECT coalesce(max(position),0)+1 FROM pending),?,1) "
                    "ON CONFLICT(id) DO NOTHING", (event, body, digest, priority(msg)))
                if not added.rowcount and self.db.execute(
                        "SELECT body,checksum FROM pending WHERE id=?", (event,)
                ).fetchone() != (body, digest):
                    raise ValueError("conflicting local event")
            super().commit(monitor, key, [])
        except BaseException:
            self.db.rollback()
            raise

    def counts(self):
        result = dict(pending=0, dead=0, deferred_transitions=0, deferred_telemetry=0)
        for deferred, dead, lane, count in self.db.execute(
                "SELECT deferred,dead,priority,count(*) FROM pending GROUP BY deferred,dead,priority"):
            name = (("deferred_transitions", "deferred_telemetry")[lane] if deferred
                    else "dead" if dead else "pending")
            result[name] += count
        return result

    def promote(self):
        # P. A single owner holds the exclusive lock. There is no second copy.
        if not self.db.execute("SELECT 1 FROM pending WHERE deferred=1 LIMIT 1").fetchone():
            return 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            occupied, = self.db.execute("SELECT count(*) FROM pending WHERE deferred=0").fetchone()
            available = min(64, max(0, self.limit - occupied))
            if not available:
                return 0
            return self.db.execute(
                "UPDATE pending SET deferred=0 WHERE position IN "
                "(SELECT position FROM pending WHERE deferred=1 ORDER BY priority,position LIMIT ?)",
                (available,)).rowcount

    def next_delivery(self, now):
        self.promote()
        row = self.db.execute(
            "SELECT id,body,checksum,attempts,due FROM pending WHERE deferred=0 AND dead=0 "
            "ORDER BY priority,position LIMIT 1").fetchone()
        if row is None or row[4] > now:
            return None
        if _checked(row[1], row[2])["idempotency_key"] != row[0]:
            raise ValueError("outbox identity mismatch")
        self.stats["attempts"] += 1
        if row[3]:
            self.stats["retries"] += 1
        return row
    # C uses the production Store.complete_delivery unchanged.


@contextmanager
def candidate(cfg):
    """Test-only injection into a fresh or explicitly prepared synthetic fixture."""
    path = cfg.database
    if path.name != "continuity-lab.sqlite":
        raise ValueError("use a disposable continuity lab path")
    version = 1
    if path.exists():
        with sqlite3.connect(path, autocommit=True) as probe:
            version, = probe.execute("PRAGMA user_version").fetchone()
        probe.close()
    if version == 1:
        with runtime.Runtime(cfg) as original:
            if any(not src.synthetic for src, _ in original.monitor.rooms):
                raise ValueError("synthetic fixtures only")
            migrate(original.store.db)
    elif version != 2:
        raise ValueError("unexpected fixture version")
    with patch.object(runtime, "Store", CandidateStore):
        rt = runtime.Runtime(cfg)
    with rt:
        yield rt
