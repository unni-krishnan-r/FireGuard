"""Bound FG3 learning history. Only verified commits can advance this journal."""
from collections import deque
import hmac
import json
import math
import re
import time

from .baseline import Baseline
from .delivery import encode
from .fusion import fuse
from .proof import mac

# Trust lifetime of the oldest retained point, independent of detector thresholds.
MAX_AGE_S = 900
FORMAT = 1


def _wall_ms():
    return time.time_ns() // 1_000_000


class _BoundBaseline(Baseline):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.rows = deque(maxlen=cfg.baseline_count)
        self.guard_rows = []
        self.guard = None
        self.issue = None
        self.blocked = False
        self.wall = 0

    def eligible(self, features):
        # An expired model may veto contamination or release, never score or clear.
        if self.blocked or not super().eligible(features):
            return False
        return self.guard is None or (self.guard.eligible(features)
                                      and not fuse(features, self.guard, self.cfg).evidence)

    def check_age(self, at):
        wall = _wall_ms()
        self.blocked = wall < self.wall
        self.wall = max(wall, self.wall)
        expired = self.rows and (at - self.rows[0][0] > MAX_AGE_S or
                                 wall - self.rows[0][1] > MAX_AGE_S * 1000)
        if not (expired or self.blocked):
            return
        if self.ready:
            self.guard_rows = list(self.rows)
            self.guard = Baseline(self.cfg)
            _rebuild(self.guard, self.guard_rows)
        self.issue = "clock_rollback" if self.blocked else "expired"
        self.rows.clear()
        self.reset()

    def status(self):
        return self.issue or ("ready" if self.ready else "learning" if self.rows else "cold")


def _rebuild(model, rows):
    if rows:
        model.samples.extend(tuple(row[5:]) for row in rows)
        model.last_update = rows[-1][0]
        model.rebuild()


def init_references(store, *, migrated=False):
    db = getattr(store, "db", store)
    db.execute("CREATE TABLE learned_refs(room TEXT PRIMARY KEY, body TEXT NOT NULL, seal TEXT NOT NULL)")
    if migrated:
        seed_migrated_references(store)


def seed_migrated_references(store):
    """Called only in the transaction creating a new v5 copy of an older store."""
    for room, cursor in store.heads.items():
        model = _BoundBaseline(store.monitor.cfg)
        model.wall = _wall_ms()
        _save(store, room, cursor, model)


def _seal(store, room, cursor, body):
    state = store.monitor.rooms[store.binding.source, room]
    anchor = encode([store.context, room, cursor.tag.hex(), float(state.last)])
    return mac(store.keys[room], b"FG3 references v1\0" + anchor.encode() + body.encode()).hex()


def _save(store, room, cursor, model):
    if not store.db.in_transaction:
        raise RuntimeError("reference requires checkpoint transaction")
    body = encode(dict(v=FORMAT, wall=model.wall, issue=model.issue, samples=list(model.rows),
                       guard=model.guard_rows))
    store.db.execute("INSERT OR REPLACE INTO learned_refs VALUES(?,?,?)",
                     (room, body, _seal(store, room, cursor, body)))


def _decode(store, room, cursor, record, at):
    body, seal = record
    cfg = store.monitor.cfg
    if (type(body) is not str or len(body) > 1024 + 512 * cfg.baseline_count or
            type(seal) is not str or not hmac.compare_digest(seal, _seal(store, room, cursor, body))):
        raise ValueError("reference integrity")
    data = json.loads(body)
    if (type(data) is not dict or set(data) != {"v", "wall", "issue", "samples", "guard"} or
            encode(data) != body or type(data["v"]) is not int or data["v"] != FORMAT or
            type(data["wall"]) is not int or data["wall"] <= 0 or
            data["issue"] not in (None, "expired", "clock_rollback")):
        raise ValueError("reference schema")
    samples, guard = data["samples"], data["guard"]
    if (any(type(rows) is not list or len(rows) > cfg.baseline_count for rows in (samples, guard))
            or guard and (len(guard) < cfg.learn_count or not data["issue"])
            or data["issue"] and len(samples) >= cfg.learn_count):
        raise ValueError("reference sizes")
    last, wall, coordinate = None, 0, (0, 0)
    for row in guard + samples:
        if type(row) is not list or len(row) != 9:
            raise ValueError("reference row")
        t, ms, gen, seq, tag, *values = row
        if (type(t) not in (int, float) or not 0 <= t <= at or
                last is not None and t - last < cfg.update_s or
                type(ms) is not int or not 0 < ms <= data["wall"] or ms < wall or
                type(gen) is not int or not 0 < gen < 2**64 or
                type(seq) is not int or not 0 < seq < 2**32 or
                not coordinate < (gen, seq) <= (cursor.generation, cursor.seq) or
                type(tag) is not str or not re.fullmatch("[0-9a-f]{32}", tag) or
                (gen, seq) == (cursor.generation, cursor.seq) and tag != cursor.tag.hex() or
                any(type(v) is not float or not math.isfinite(v) or not lo <= v <= hi
                    for v, (lo, hi) in zip(values, cfg.learn_bands, strict=True))):
            raise ValueError("reference provenance")
        last, wall, coordinate = t, ms, (gen, seq)
    model = _BoundBaseline(cfg)
    model.wall, model.issue = data["wall"], data["issue"]
    if guard:
        model.guard_rows = guard
        model.guard = Baseline(cfg)
        _rebuild(model.guard, guard)
    # Do not accumulate an immature training set across repeated restarts.
    if len(samples) >= cfg.learn_count:
        model.rows.extend(samples)
        _rebuild(model, samples)
    model.check_age(at)
    return model


def restore_references(store):
    """Restore after verified cursors. Quarantine damage without mutating the damaged row."""
    store._references = {}
    store.reference_state = {}
    if any(room not in store.heads for room, in store.db.execute("SELECT room FROM learned_refs")):
        raise ValueError("reference outside verified enrollment")
    for room in store.binding.rooms:
        model = _BoundBaseline(store.monitor.cfg)
        cursor = store.heads.get(room)
        if cursor is not None:
            state = store.monitor.rooms[store.binding.source, room]
            record = store.db.execute("SELECT body,seal FROM learned_refs WHERE room=?", (room,)).fetchone()
            try:
                if record is None:
                    raise ValueError("missing reference")
                model = _decode(store, room, cursor, record, state.clock)
            except (ValueError, TypeError, RecursionError, OverflowError):
                model.issue, model.blocked = "invalid", True
            else:
                # Persist the wall high-water mark even across repeated receiver opens.
                if not store.inspect_only:
                    _save(store, room, cursor, model)
            state.baseline = model
        store._references[room] = model
        store.reference_state[room] = "restored" if model.ready else model.status()


def prepare_reference(store, room, at):
    """Recheck wall and elapsed freshness before scoring each verified input."""
    model = store._references[room]
    state = store.monitor._room(store.binding.source, room, at)
    state.baseline = model
    if model.issue == "invalid":
        return
    if model.rows and not model.ready and model.rows[-1][2] != store.staged[0].cursor.generation:
        model.rows.clear()
        model.reset()
    model.check_age(at)
    store.reference_state[room] = model.status()


def stage_reference(store, sample):
    """Advance history and bind it to this frame in the room/incident transaction."""
    room, cursor = sample.room, sample.cursor
    state = store.monitor.rooms[store.binding.source, room]
    model = store._references[room]
    if model.issue == "invalid":
        return
    if model.last_update == state.last:
        model.rows.append([state.last, model.wall, cursor.generation, cursor.seq,
                           cursor.tag.hex(), *model.samples[-1]])
        if model.ready:
            model.guard_rows = []
            model.guard = model.issue = None
    if model is not state.baseline or len(model.rows) != len(model.samples):
        raise ValueError("reference provenance mismatch")
    _save(store, room, cursor, model)
    store.reference_state[room] = model.status()
