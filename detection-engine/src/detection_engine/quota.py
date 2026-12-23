"""Project-wide local write reservations, independent of acquisition databases."""
from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
KINDS = ("telemetry", "incident", "severity", "health", "status", "marker", "other")
DEFAULT = 18_000


class BudgetStop(Exception):
    """The caller must leave the outbox head untouched."""


def quota_day(epoch):
    return datetime.fromtimestamp(epoch, PACIFIC).date().isoformat()


class WriteBudget:
    """One durable file per project, shared by all sessions and worker threads."""

    @classmethod
    def initialize(cls, path, project, *, limit=DEFAULT, reserve=None, hold_first_day=False):
        if reserve is None:
            reserve = min(100, limit // 10)
        if (type(limit) is not int or not 1 <= limit <= 20000 or
                type(reserve) is not int or not 0 <= reserve < limit or not project):
            raise ValueError("invalid quota configuration")
        path = Path(path).resolve()
        path.touch(exist_ok=False)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE policy(project TEXT, cap INTEGER, reserve INTEGER, last REAL)")
            db.execute("INSERT INTO policy VALUES(?,?,?,?)", (project, limit, reserve, time.time()))
            db.execute("""CREATE TABLE charges(day TEXT, kind TEXT, used INTEGER NOT NULL
                       CHECK(used>0), PRIMARY KEY(day,kind))""")
            if hold_first_day:
                # Reserve all slots atomically when prior usage cannot be reconciled.
                # This category is a reservation, never a measure of remote writes.
                db.execute("INSERT INTO charges VALUES(?, 'unreconciled_hold', ?)",
                           (quota_day(time.time()), limit))
        return cls(path, project)

    def __init__(self, path, project, *, reviewed_day=None):
        self.path = Path(path).resolve(strict=True)
        self.project = project
        self._reviewed_day = reviewed_day
        self._origin = time.time(), time.monotonic()
        with closing(self._open()) as db:
            self.limit, self.reserve, _ = self._policy(db)

    def _open(self):
        db = sqlite3.connect(self.path.as_uri()+"?mode=rw", uri=True, timeout=.5)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _policy(self, db):
        rows = db.execute("SELECT project,cap,reserve,last FROM policy").fetchall()
        if len(rows) != 1:
            raise BudgetStop("budget_storage")
        project, limit, reserve, last = rows[0]
        if (project != self.project or type(limit) is not int or type(reserve) is not int
                or not 0 <= reserve < limit <= 20000 or not math.isfinite(last)):
            raise BudgetStop("budget_storage")
        return limit, reserve, last

    def usage(self):
        with closing(self._open()) as db:
            self._policy(db)
            return dict(db.execute("SELECT kind,used FROM charges WHERE day=?", (quota_day(time.time()),)))

    def charge(self, kind):
        if kind not in KINDS:
            raise ValueError("unknown write type")
        try:
            with closing(self._open()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                limit, reserve, last = self._policy(db)
                if (limit, reserve) != (self.limit, self.reserve):
                    raise BudgetStop("budget_storage")
                now = time.time()
                wall, mono = self._origin
                if (not math.isfinite(now) or now < last or
                        (last < self._origin[0] - 26*3600 and self._reviewed_day != quota_day(now)) or
                        abs((now-wall)-(time.monotonic()-mono)) > 5):
                    raise BudgetStop("budget_clock")
                local = datetime.fromtimestamp(now, PACIFIC)
                # The documented reset is approximate. Avoid issuing RPCs at midnight.
                if local.hour*60+local.minute not in range(2, 1438):
                    raise BudgetStop("budget_boundary")
                day = quota_day(now)
                used, = db.execute("SELECT coalesce(sum(used),0) FROM charges WHERE day=?", (day,)).fetchone()
                if used >= limit:
                    raise BudgetStop("daily_budget")
                if kind in ("telemetry", "status", "other") and used >= limit-reserve:
                    raise BudgetStop("priority_reserve")
                db.execute("UPDATE policy SET last=?", (now,))
                db.execute("""INSERT INTO charges VALUES (?,?,1)
                           ON CONFLICT(day,kind) DO UPDATE SET used=used+1""", (day, kind))
                # Commit before the caller can send. There are deliberately no refunds.
        except (OSError, sqlite3.Error, OverflowError, TypeError, ValueError) as exc:
            raise BudgetStop("budget_storage") from exc
