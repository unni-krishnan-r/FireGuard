"""SQLite v2. A single owner persists observations before scheduling sync."""
from collections import Counter
import json
import logging
from pathlib import Path
import shutil
import sqlite3
import time

from .delivery import Store, encode, fingerprint, _checked

VERSION = 2
BATCH = 64
BURST = 7
PREFETCH = 3
DISK_RESERVE = 16 * 1024**2
LOG = logging.getLogger("fireguard")


def retain_sample(reading, snap, interval):
    """Opt-in. Thin only uneventful, fully healthy, non-incident telemetry."""
    return bool(reading and interval and (
        reading.seq % interval == 0 or snap.incident_id or snap.transition or
        snap.health != "HEALTHY" or snap.severity != "NORMAL"))


def _scope(msg):
    return msg["stream"] + "/" + msg["room"]


def upgrade_schema(db):
    """Must be inside the same transaction as creation or explicit migration."""
    if not db.in_transaction:
        raise RuntimeError("migration needs a transaction")
    db.execute("ALTER TABLE pending ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
    db.execute("ALTER TABLE pending ADD COLUMN priority INTEGER NOT NULL DEFAULT 0 "
               "CHECK(priority IN (0,1))")
    db.execute("ALTER TABLE pending ADD COLUMN deferred INTEGER NOT NULL DEFAULT 0 "
               "CHECK(deferred IN (0,1) AND (deferred=0 OR (dead=0 AND attempts=0 AND due=0)))")
    db.execute("ALTER TABLE pending ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
    db.execute("ALTER TABLE pending ADD COLUMN since REAL NOT NULL DEFAULT 0")
    db.execute("""UPDATE pending SET position=rowid, priority=(json_extract(body,'$.kind')='telemetry'),
                  scope=json_extract(body,'$.stream') || '/' || json_extract(body,'$.room'), since=?""",
               (time.time(),))
    db.execute("CREATE UNIQUE INDEX resident_position ON pending(position)")
    db.execute("CREATE INDEX dispatch ON pending(deferred,dead,priority,position)")
    db.execute("CREATE INDEX predecessor ON pending(scope,priority,dead,position)")
    db.execute("CREATE INDEX oldest ON pending(since)")
    db.execute("CREATE TABLE scheduling(singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
               "streak INTEGER NOT NULL CHECK(streak BETWEEN 0 AND 7))")
    db.execute("INSERT INTO scheduling VALUES(1,0)")


class ContinuityStore(Store):
    version = VERSION

    def _initialize(self):
        upgrade_schema(self.db)

    def _validate_storage(self):
        streak = self.db.execute("SELECT streak FROM scheduling WHERE singleton=1").fetchone()
        if not streak or type(streak[0]) is not int or not 0 <= streak[0] <= BURST:
            raise ValueError("invalid scheduling state")
        self.sync_error = False
        self._disk_path = Path(self.db.execute("PRAGMA database_list").fetchone()[2]).parent
        self._disk_checked = None
        self._disk_free = None
        self.totals = Counter()
        previous = 0
        for pos, lane, scope, since, deferred, dead, attempts, due, body in self.db.execute(
                "SELECT position,priority,scope,since,deferred,dead,attempts,due,body "
                "FROM pending ORDER BY position"):
            msg = json.loads(body)
            if (type(pos) is not int or pos <= previous or scope != _scope(msg)
                    or lane != int(msg["kind"] == "telemetry")
                    or type(since) is not float or not 0 < since < float("inf")
                    or deferred not in (0, 1) or deferred and (dead or attempts or due)):
                raise ValueError("invalid continuity metadata")
            self.totals[deferred, dead, lane] += 1
            previous = pos

    def _stage(self, messages):
        added = Counter()
        for msg in messages:
            body, event = encode(msg), msg["idempotency_key"]
            checksum, lane = fingerprint(body), int(msg["kind"] == "telemetry")
            result = self.db.execute(
                "INSERT INTO pending(id,body,checksum,position,priority,deferred,scope,since) "
                "VALUES(?,?,?,(SELECT coalesce(max(position),0)+1 FROM pending),?,1,?,?) "
                "ON CONFLICT(id) DO NOTHING", (event, body, checksum, lane, _scope(msg), time.time()))
            if result.rowcount:
                added[1, 0, lane] += 1
            elif self.db.execute("SELECT body,checksum FROM pending WHERE id=?", (event,)
                                 ).fetchone() != (body, checksum):
                raise ValueError("conflicting outbox event")
        return added

    def commit(self, monitor, key, messages):
        # The owner cache changes only after SQLite confirms the entire local group.
        self.totals.update(super().commit(monitor, key, messages))

    def counts(self):
        t = self.totals
        return dict(pending=t[0, 0, 0]+t[0, 0, 1], dead=t[0, 1, 0]+t[0, 1, 1],
                    deferred=t[1, 0, 0]+t[1, 0, 1])

    def status(self):
        c = self.counts()
        oldest, = self.db.execute("SELECT min(since) FROM pending").fetchone()
        now = time.monotonic()
        if self._disk_checked is None or now - self._disk_checked >= 5:
            try:
                free = shutil.disk_usage(self._disk_path).free
            except OSError:
                free = None
            if (free is None or free <= DISK_RESERVE) and (
                    self._disk_checked is None or self._disk_free is not None and self._disk_free > DISK_RESERVE):
                LOG.error(encode(dict(event="checkpoint_disk_pressure", free_bytes=free)))
            self._disk_free, self._disk_checked = free, now
        pressure = self._disk_free is None or self._disk_free <= DISK_RESERVE
        return dict(**c, outstanding=sum(c.values()), deferred_telemetry=self.totals[1, 0, 1],
                    deferred_transitions=self.totals[1, 0, 0],
                    storage_pressure=pressure, storage_free_bytes=self._disk_free,
                    storage_margin_bytes=None if self._disk_free is None else self._disk_free - DISK_RESERVE,
                    oldest_outstanding_age_s=None if oldest is None else max(0., time.time()-oldest),
                    reconciliation_required=bool(c["dead"]), sync_error=self.sync_error,
                    sync_degraded=bool(pressure or self.sync_error or c["dead"] or c["deferred"]
                                       or c["pending"] >= self.limit))

    def _telemetry_turn(self):
        return self.db.execute("SELECT streak FROM scheduling WHERE singleton=1").fetchone()[0] >= BURST

    def _candidates(self, deferred, lane, limit):
        # A dead transition fences later transitions for its stream and room.
        # Never skip an earlier retry within the same priority.
        guard = ""
        if lane == 0 and self.totals[0, 1, 0]:
            guard = """AND NOT EXISTS (SELECT 1 FROM pending old WHERE old.scope=p.scope
                       AND old.priority=0 AND old.dead=1 AND old.position<p.position)"""
        return self.db.execute(
            "SELECT position FROM pending p WHERE deferred=? AND dead=0 AND priority=? "
            + guard + " ORDER BY position LIMIT ?", (deferred, lane, limit)).fetchall()

    def promote(self, *, transitions_only=False):
        c = self.counts()
        free = min(BATCH, self.limit - c["pending"] - c["dead"])
        if (self.sync_error or not c["deferred"] or free <= 0
                or transitions_only and not self.totals[1, 0, 0]):
            return 0
        moved = Counter()
        # Reserve one turn for telemetry under sustained transition pressure.
        serve_sample = self._telemetry_turn() and not self.totals[0, 0, 1]
        order = ((1, 1), (0, BATCH), (1, BATCH)) if serve_sample else ((0, BATCH), (1, BATCH))
        if transitions_only:
            order = ((0, BATCH),)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for lane, cap in order:
                if not free or not self.totals[1, 0, lane]:
                    continue
                positions = self._candidates(1, lane, min(free, cap))
                self.db.executemany("UPDATE pending SET deferred=0 WHERE position=?", positions)
                moved[lane] += len(positions)
                free -= len(positions)
        for lane, n in moved.items():
            self.totals[1, 0, lane] -= n
            self.totals[0, 0, lane] += n
        return sum(moved.values())

    def _make_room(self, limit, now, *, allow_samples=True):
        """Exchange admission only. No SDK operation may be in flight."""
        if (not self.totals[1, 0, 0] or
                not (self.totals[0, 0, 0] or allow_samples and self.totals[0, 0, 1])):
            return
        eligible = self.db.execute("""
            SELECT position FROM pending p WHERE deferred=1 AND dead=0 AND priority=0
              AND NOT EXISTS (SELECT 1 FROM pending old WHERE old.scope=p.scope
                AND old.priority=0 AND old.position<p.position AND (old.dead=1 OR old.due>?))
            ORDER BY position LIMIT ?""", (now, limit)).fetchall()
        if not eligible:
            return
        # Never let a failed room monopolize all admitted slots with unattempted
        # followers. Keep the dead/retrying row resident and its suffix ordered.
        blocked = self.db.execute("""
            SELECT position FROM pending p WHERE deferred=0 AND dead=0 AND priority=0
              AND attempts=0 AND due=0
              AND EXISTS (SELECT 1 FROM pending old WHERE old.scope=p.scope
                AND old.priority=0 AND old.position<p.position AND (old.dead=1 OR old.due>?))
            ORDER BY position DESC LIMIT ?""", (now, len(eligible))).fetchall()
        samples = []
        if allow_samples and self.totals[0, 0, 1] and len(blocked) < len(eligible):
            samples = self.db.execute("SELECT position FROM pending WHERE deferred=0 "
                                      "AND priority=1 AND dead=0 AND attempts=0 AND due=0 "
                                      "ORDER BY position DESC LIMIT ?", (len(eligible)-len(blocked),)).fetchall()
        count = len(samples) + len(blocked)
        if not count:
            return
        with self.db:
            self.db.executemany("UPDATE pending SET deferred=1 WHERE position=?", blocked+samples)
            self.db.executemany("UPDATE pending SET deferred=0 WHERE position=?", eligible[:count])
        # Transition-for-transition swaps have zero net effect on lane counts.
        self.totals[0, 0, 1] -= len(samples)
        self.totals[1, 0, 1] += len(samples)
        self.totals[1, 0, 0] -= len(samples)
        self.totals[0, 0, 0] += len(samples)

    def priority_delivery(self, now):
        """Reserve mode only, with no request in flight. Keep transition fences intact."""
        if self.sync_error:
            return None
        self.promote(transitions_only=True)
        if not self._candidates(0, 0, 1):
            self._make_room(1, now)
        return self.next_delivery(now, transitions_only=True)

    def dispatch_batch(self, now, limit, transitions_only):
        """Read immutable owner-side snapshots. A failed predecessor cancels its suffix."""
        if self.sync_error:
            return ()
        if not 1 <= limit <= PREFETCH:
            raise ValueError("invalid dispatch window")
        self.promote(transitions_only=transitions_only)
        streak, = self.db.execute("SELECT streak FROM scheduling WHERE singleton=1").fetchone()
        def ready(lane):
            if not self.totals[0, 0, lane]:
                return []
            # An outstanding retry fences only its own room and lane. A terminal
            # transition fences the room's later transitions until reconciliation.
            return self.db.execute("""
                SELECT id,body,checksum,attempts,due FROM pending p
                WHERE deferred=0 AND dead=0 AND priority=? AND due<=?
                  AND NOT EXISTS (SELECT 1 FROM pending old WHERE old.scope=p.scope
                    AND old.priority=p.priority AND old.position<p.position AND
                    (old.deferred=1 OR old.dead=0 AND old.due>? OR old.dead=1 AND p.priority=0))
                ORDER BY position LIMIT ?""", (lane, now, now, limit)).fetchall()
        transitions = ready(0)
        # Exchange slots only if a transition is due. Preserve any owed telemetry turn.
        if len(transitions) < limit and self.totals[1, 0, 0]:
            available = limit-len(transitions)
            if not transitions_only and streak < BURST:
                available = min(available, BURST-streak)
            self._make_room(available, now, allow_samples=transitions_only or streak < BURST)
            transitions = ready(0)
        lanes = [transitions, [] if transitions_only else ready(1)]
        rows = []
        while len(rows) < limit and any(lanes):
            if (rows and not transitions_only and streak >= BURST
                    and not lanes[1] and self.totals[1, 0, 1]):
                # Do not fill the last lookahead slots across a telemetry turn.
                # The preceding ACK will let promote() admit a deferred sample.
                break
            lane = 1 if lanes[1] and (streak >= BURST or not lanes[0]) else 0
            row = lanes[lane].pop(0)
            if _checked(row[1], row[2])["idempotency_key"] != row[0]:
                raise ValueError("outbox identity mismatch")
            rows.append(row)
            streak = 0 if lane else streak + 1
        return tuple(rows)

    def next_delivery(self, now, *, transitions_only=False):
        if self.sync_error:
            return None
        if transitions_only:
            self.promote(transitions_only=True)
        else:
            self.promote()
        lanes = (1, 0) if self._telemetry_turn() else (0, 1)
        for lane in ((0,) if transitions_only else lanes):
            head = self._candidates(0, lane, 1)
            if head:
                row = self.db.execute("SELECT id,body,checksum,attempts,due FROM pending "
                                      "WHERE position=?", head[0]).fetchone()
                if row[4] <= now:
                    return self._checked_head(row)
        return None

    def _eligible(self, key):
        return self.db.execute("SELECT deferred FROM pending WHERE id=?", (key,)).fetchone() == (0,)

    def _on_receipt(self, key):
        self.db.execute("""UPDATE scheduling SET streak=CASE
            WHEN (SELECT priority FROM pending WHERE id=?)=1 THEN 0 ELSE min(7,streak+1) END""", (key,))

    def complete_delivery(self, row, ack, now, retries=3, delay=1.0):
        accepted, advance = super().complete_delivery(row, ack, now, retries, delay)
        if advance:
            lane = int(json.loads(row[1])["kind"] == "telemetry")
            self.totals[0, 0, lane] -= 1
            if not accepted:
                self.totals[0, 1, lane] += 1
        return accepted, advance

    def sync_failure(self):
        # No further dispatch until a verified reopen. Never carry a failed
        # transaction into the next local checkpoint.
        self.sync_error = True
        try:
            self.db.rollback()
            self.totals = Counter({(wait, dead, lane): n for wait, dead, lane, n in self.db.execute(
                "SELECT deferred,dead,priority,count(*) FROM pending GROUP BY deferred,dead,priority")})
        except sqlite3.Error:
            self.failed = True
            raise
