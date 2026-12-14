"""Single-writer SQLite checkpoints and a provisional, transport-free outbox."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import time
from typing import Protocol

from .contract import MOD, ROOM, Source
from .continuity import History
from .corpus import NOTICE
from .fusion import Health, Severity
from .monitor import Monitor

VERSION = "fireguard.proposal.v1"
STORE = 1


def encode(data) -> str:
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))


def fingerprint(text: str) -> str:
    return sha256(text.encode("utf8")).hexdigest()


@dataclass(frozen=True)
class Ack:
    key: str
    accepted: bool
    retryable: bool = True


class Adapter(Protocol):
    def send(self, envelope: dict) -> Ack: ...


class MockBackend:
    """In-memory test double only. Never opens a socket."""
    def __init__(self, failures: int = 0):
        self.failures = failures
        self.received = {}

    def send(self, envelope: dict) -> Ack:
        key = envelope["idempotency_key"]
        if self.failures:
            self.failures -= 1
            return Ack(key, False)
        self.received.setdefault(key, envelope)
        return Ack(key, True)


def envelopes(state, snap, reading, advice, model_id, sample):
    """Only structured measurements and decisions. No raw lines, credentials or port paths."""
    key = [state.source.name, state.source.synthetic, state.room]
    common = dict(schema=VERSION, notice=NOTICE, room=state.room,
                  stream=fingerprint(encode(key[:2]))[:16], synthetic=state.source.synthetic,
                  at_s=state.clock, config=state.cfg.version, model=model_id)
    t = snap.transition
    items = []
    if sample and reading is not None:
        items.append(("telemetry", {"sequence": reading.seq, "advisory": asdict(advice), "fields": {
            name: asdict(getattr(reading, name))
            for name in ("temperature_c", "humidity_pct", "mq2_adc", "flame_adc")}}))
    if t:
        body = asdict(t)
        del body["source"]
        body["advisory"] = asdict(advice)
        if t.action in ("open", "escalate", "close"):
            items.append(("incident", body))
        if t.previous != t.severity:
            items.append(("severity", body))
        if t.previous_health != t.health:
            items.append(("health", body))
    for kind, payload in items:
        identity = t.transition_id if kind != "telemetry" else [state.clock, reading.seq]
        yield dict(common, kind=kind, payload=payload,
                   idempotency_key=fingerprint(encode([VERSION, key, kind, identity])))


def _checked(payload, checksum):
    if fingerprint(payload) != checksum:
        raise ValueError("state checksum mismatch")
    return json.loads(payload)


class Store:
    """One local writer. Never silently erase unknown or damaged databases."""
    def __init__(self, path: Path, monitor: Monitor, limit: int = 10000):
        self.limit = limit
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        self.db = sqlite3.connect(path)
        try:
            self.db.execute("PRAGMA trusted_schema=OFF")
            signature = fingerprint(encode(asdict(monitor.cfg)))
            if new:
                with self.db:
                    self.db.executescript("""
                      BEGIN IMMEDIATE;
                      CREATE TABLE config(signature TEXT);
                      CREATE TABLE rooms(id TEXT PRIMARY KEY, body TEXT, checksum TEXT);
                      CREATE TABLE pending(id TEXT PRIMARY KEY, body TEXT, checksum TEXT,
                          attempts INTEGER DEFAULT 0, due REAL DEFAULT 0, dead INTEGER DEFAULT 0);
                    """)
                    self.db.execute("INSERT INTO config VALUES (?)", (signature,))
                    self.db.execute(f"PRAGMA user_version={STORE}")
            if (self.db.execute("PRAGMA user_version").fetchone()[0] != STORE
                    or self.db.execute("PRAGMA quick_check").fetchone() != ("ok",)
                    or self.db.execute("SELECT signature FROM config").fetchall() != [(signature,)]):
                raise ValueError("incompatible checkpoint")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            for row_id, data, checksum in self.db.execute("SELECT id,body,checksum FROM rooms"):
                item = _checked(data, checksum)
                if row_id != fingerprint(encode(item["key"])):
                    raise ValueError("checkpoint identity mismatch")
                self._restore(monitor, item)
            for row_id, data, checksum in self.db.execute("SELECT id,body,checksum FROM pending"):
                if _checked(data, checksum)["idempotency_key"] != row_id:
                    raise ValueError("outbox identity mismatch")
        except Exception:
            self.db.close()
            raise

    @staticmethod
    def _restore(monitor, item):
        name, synthetic, room = item["key"]
        if not ROOM.fullmatch(room) or len(room) > 15 or type(synthetic) is not bool:
            raise ValueError("invalid persisted identity")
        source = Source(name, synthetic)
        state = monitor._room(source, room, item["clock"])
        state.incident = item["incident"]
        state.severity = Severity(item["severity"])
        state.health = Health(item["health"])
        active = state.severity in (Severity.CRITICAL, Severity.WARNING, Severity.WATCH)
        if active != bool(state.incident):
            raise ValueError("incident state mismatch")
        state.last, state.start = item["last"], item["start"]
        if not 0 <= state.start <= state.clock or (
                state.last is not None and not state.start <= state.last <= state.clock):
            raise ValueError("invalid persisted time")
        # Never restore a NORMAL assessment without its learned reference.
        if not active:
            state.severity = Severity.UNKNOWN
        if state.health not in (Health.STALE, Health.OFFLINE):
            state.health = Health.STARTUP
        if item["head"] is not None:
            head = item["head"]
            seen, missing = set(item["seen"]), set(item["missing"])
            if (head not in seen or seen & missing or any(
                type(n) is not int or not 0 <= n < MOD or (head-n) % MOD > monitor.tracker.window
                for n in seen | missing)):
                raise ValueError("invalid sequence history")
            monitor.tracker.histories[source, room] = History(head, seen, missing)

    def commit(self, monitor, key, messages):
        s = monitor.rooms[key]
        identity = [s.source.name, s.source.synthetic, s.room]
        h = monitor.tracker.histories.get(key)
        data = encode(dict(key=identity, clock=s.clock, last=s.last, start=s.start,
                           incident=s.incident, severity=s.severity, health=s.health,
                           head=h.head if h else None, seen=sorted(h.seen) if h else [],
                           missing=sorted(h.missing) if h else []))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO rooms VALUES (?,?,?)",
                            (fingerprint(encode(identity)), data, fingerprint(data)))
            for msg in messages:
                body = encode(msg)
                self.db.execute("INSERT OR IGNORE INTO pending(id,body,checksum) VALUES(?,?,?)",
                                (msg["idempotency_key"], body, fingerprint(body)))
            if messages and self.db.execute("SELECT count(*) FROM pending").fetchone()[0] > self.limit:
                raise OverflowError("outbox full: drain and replay from last committed sample")

    def deliver(self, backend: Adapter, *, now: float | None = None, budget: int = 64,
                retries: int = 3, delay: float = 1.0) -> int:
        """At-least-once, oldest first. Retry on subsequent calls, never sleep here."""
        now = time.time() if now is None else now
        if not (0 <= retries <= 10 and 1 <= budget <= 10000 and 0 < delay <= 60 and math.isfinite(now)):
            raise ValueError("invalid delivery policy")
        total = 0
        for _ in range(budget):
            row = self.db.execute("SELECT id,body,checksum,attempts,due FROM pending "
                                  "WHERE dead=0 ORDER BY rowid LIMIT 1").fetchone()
            if row is None or row[4] > now:
                break
            key, body, checksum, attempts, _ = row
            msg = _checked(body, checksum)
            try:
                ack = backend.send(msg)
            except OSError:
                ack = Ack(key, False)
            if not isinstance(ack, Ack) or ack.key != key:
                ack = Ack(key, False)
            with self.db:
                if ack.accepted is True:
                    self.db.execute("DELETE FROM pending WHERE id=?", (key,))
                    total += 1
                else:
                    dead = not ack.retryable or attempts >= retries
                    self.db.execute("UPDATE pending SET attempts=?, due=?, dead=? WHERE id=?",
                                    (attempts+1, now+delay*2**min(attempts, 10), dead, key))
                    if not dead:
                        break
        return total

    def counts(self):
        total, dead = self.db.execute("SELECT count(*),coalesce(sum(dead),0) FROM pending").fetchone()
        return dict(pending=total-dead, dead=dead)

    def persisted_health(self):
        """Last committed facts, separate from the conservative cold-start state."""
        counts = {}
        for data, checksum in self.db.execute("SELECT body,checksum FROM rooms"):
            state = _checked(data, checksum)["health"]
            counts[state] = counts.get(state, 0) + 1
        return counts

    def close(self):
        self.db.close()
