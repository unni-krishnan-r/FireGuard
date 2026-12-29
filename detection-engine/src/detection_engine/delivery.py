"""Single-writer SQLite checkpoints and a provisional, transport-free outbox."""
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
import logging
from pathlib import Path
import re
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
EXPERIMENT = "EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY"
MOCK_NOTICE = "MOCK SERIAL / SYNTHETIC / " + EXPERIMENT
LIVE_NOTICE = "SERIAL INPUT / " + EXPERIMENT
REPLAY_NOTICE = "RECORDED REPLAY / " + EXPERIMENT
LOG = logging.getLogger("fireguard")
BUSY_MS = 500
ROOM_FIELDS = {"key", "clock", "last", "start", "incident", "severity", "health",
               "head", "seen", "missing"}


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
        body = encode(envelope)
        if key not in self.received:
            # Keep a detached JSON snapshot, even if the caller mutates its input.
            self.received[key] = json.loads(body)
        elif encode(self.received[key]) != body:
            return Ack(key, False, retryable=False)
        return Ack(key, True)


def source_notice(source):
    if not source.synthetic and source.name.startswith("fg3-gateway:"):
        return "FG3 GATEWAY / " + EXPERIMENT
    if source.name.startswith("session-replay:"):
        return REPLAY_NOTICE
    if source.synthetic:
        return MOCK_NOTICE if source.name.startswith("mock-serial:") else NOTICE
    return LIVE_NOTICE if source.name.startswith("gateway:") else EXPERIMENT


def envelopes(state, snap, reading, advice, model_id, sample):
    """Only structured measurements and decisions. No raw lines, credentials or port paths."""
    key = [state.source.name, state.source.synthetic, state.room]
    common = dict(schema=VERSION, notice=source_notice(state.source), room=state.room,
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
    if not isinstance(payload, str) or fingerprint(payload) != checksum:
        raise ValueError("state checksum mismatch")
    data = json.loads(payload)
    if not isinstance(data, dict) or encode(data) != payload:
        raise ValueError("invalid canonical state")
    return data


def _time(value):
    return type(value) in (int, float) and 0 <= value < float("inf")


def _identifier(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{24}", value)


def _pending(row, sources, config):
    key, body, checksum, attempts, due, dead = row
    if (type(attempts) is not int or not 0 <= attempts <= 11 or not _time(due)
            or type(dead) is not int or dead not in (0, 1)
            or (not attempts and (dead or due)) or (attempts == 11 and not dead)):
        raise ValueError("invalid outbox retry state")
    msg = _checked(body, checksum)
    kind, payload = msg["kind"], msg["payload"]
    identity = sources[msg["stream"], msg["room"]]
    # Older v1 outboxes used the original notice for every stream.
    if (msg["schema"] != VERSION or msg["notice"] not in (NOTICE, source_notice(Source(*identity[:2])))
            or msg["config"] != config
            or msg["synthetic"] is not identity[1] or not _time(msg["at_s"])
            or not isinstance(payload, dict) or not isinstance(payload["advisory"], dict)):
        raise ValueError("invalid outbox envelope")
    if kind == "telemetry":
        seq = payload["sequence"]
        if type(seq) is not int or not 0 <= seq < MOD or not isinstance(payload["fields"], dict):
            raise ValueError("invalid telemetry")
        event_id = [msg["at_s"], seq]
    else:
        event_id = payload["transition_id"]
        incident = payload["incident_id"]
        if (kind not in ("incident", "health", "severity") or not _identifier(event_id)
                or payload["room"] != msg["room"] or payload["at_s"] != msg["at_s"]
                or payload["config_version"] != config
                or payload["action"] not in ("open", "close", "escalate", "state", "health")
                or ((kind == "incident" or incident is not None) and not _identifier(incident))):
            raise ValueError("invalid transition")
        for field in ("previous", "severity"):
            Severity(payload[field])
        for field in ("previous_health", "health"):
            Health(payload[field])
    if (msg["idempotency_key"] != key or
            fingerprint(encode([VERSION, identity, kind, event_id])) != key):
        raise ValueError("outbox identity mismatch")


class Store:
    """One local writer. Never silently erase unknown or damaged databases."""
    version = None  # Legacy callers (including the isolated v2 lab) use STORE.

    def __init__(self, path: Path, monitor: Monitor, limit: int = 10000, *, binding=None,
                 inspect_only=False):
        self.limit = limit
        self.background_active = False
        self.stats = Counter()
        self.failed = False
        self.inspect_only = inspect_only
        if not inspect_only:
            path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        if inspect_only:
            # A closed checkpoint, under the caller's site lock. Never ignore
            # a WAL or hot journal when inspecting the persisted cursor.
            if new or any(Path(str(path)+suffix).exists() for suffix in ("-wal", "-journal")):
                raise ValueError("checkpoint requires SQLite reconciliation")
            self.db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
        else:
            self.db = sqlite3.connect(path, timeout=BUSY_MS / 1000)
        try:
            self.db.execute("PRAGMA trusted_schema=OFF")
            # A second cold monitor must never replace a newer incident. Hold
            # ownership across transactions, including while waiting for input.
            if not inspect_only and self.db.execute("PRAGMA locking_mode=EXCLUSIVE").fetchone() != ("exclusive",):
                raise sqlite3.OperationalError("cannot reserve checkpoint")
            signature = fingerprint(encode(asdict(monitor.cfg)))
            version = self.version or STORE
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
                    self._initialize()
                    if binding is not None:
                        self.db.execute("CREATE TABLE session_binding(body TEXT NOT NULL)")
                        self.db.execute("INSERT INTO session_binding VALUES (?)", (encode(binding.public()),))
                    self.db.execute(f"PRAGMA user_version={version}")
            if (self.db.execute("PRAGMA user_version").fetchone()[0] != version
                    or self.db.execute("PRAGMA quick_check").fetchone() != ("ok",)
                    or self.db.execute("SELECT signature FROM config").fetchall() != [(signature,)]):
                raise ValueError("incompatible checkpoint")
            bound = self.db.execute("SELECT 1 FROM sqlite_schema WHERE name='session_binding'").fetchone()
            if (bool(bound) != (binding is not None) or bound and
                    self.db.execute("SELECT body FROM session_binding").fetchall() != [(encode(binding.public()),)]):
                raise ValueError("checkpoint session mismatch")
            if inspect_only:
                self.db.execute("BEGIN")
            else:
                if self.db.execute("PRAGMA journal_mode=WAL").fetchone() != ("wal",):
                    raise sqlite3.OperationalError("WAL unavailable")
                self.db.execute("PRAGMA synchronous=FULL")
                self.db.execute("BEGIN IMMEDIATE")
            sources = {}
            for row_id, data, checksum in self.db.execute("SELECT id,body,checksum FROM rooms"):
                item = _checked(data, checksum)
                if row_id != fingerprint(encode(item["key"])):
                    raise ValueError("checkpoint identity mismatch")
                self._restore(monitor, item)
                name, synthetic, room = item["key"]
                if binding and (Source(name, synthetic) != binding.source or room not in binding.rooms):
                    raise ValueError("restored room outside session")
                sources[fingerprint(encode([name, synthetic]))[:16], room] = item["key"]
            for row in self.db.execute("SELECT id,body,checksum,attempts,due,dead FROM pending"):
                _pending(row, sources, monitor.cfg.version)
            if not inspect_only:
                self.db.execute("CREATE INDEX IF NOT EXISTS pending_status ON pending(dead)")
            self._validate_storage()
            self.db.commit()
        except (KeyError, TypeError, RecursionError, IndexError) as exc:
            self.db.close()
            raise ValueError("malformed checkpoint") from exc
        except BaseException:
            self.db.close()
            raise

    def _initialize(self):
        pass

    def _validate_storage(self):
        pass

    @staticmethod
    def _restore(monitor, item):
        if set(item) != ROOM_FIELDS or not isinstance(item["key"], list):
            raise ValueError("unexpected checkpoint fields")
        name, synthetic, room = item["key"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 256 or
                not ROOM.fullmatch(room) or len(room) > 15 or type(synthetic) is not bool):
            raise ValueError("invalid persisted identity")
        if not all(_time(item[k]) for k in ("start", "clock")) or (
                item["last"] is not None and not _time(item["last"])):
            raise ValueError("invalid checkpoint time")
        source = Source(name, synthetic)
        state = monitor._room(source, room, item["clock"])
        state.incident = item["incident"]
        state.severity = Severity(item["severity"])
        state.health = Health(item["health"])
        active = state.severity in (Severity.CRITICAL, Severity.WARNING, Severity.WATCH)
        if ((active and (not _identifier(state.incident) or item["last"] is None))
                or (not active and state.incident is not None)):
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
        if not all(isinstance(item[k], list) for k in ("seen", "missing")):
            raise ValueError("invalid history")
        if item["head"] is None:
            if item["seen"] or item["missing"]:
                raise ValueError("history without head")
        else:
            head = item["head"]
            seen, missing = set(item["seen"]), set(item["missing"])
            if (type(head) is not int or state.last is None or
                len(seen) != len(item["seen"]) or len(missing) != len(item["missing"]) or
                head not in seen or seen & missing or any(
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
            return self._stage(messages)

    def _stage(self, messages):
        for msg in messages:
            body = encode(msg)
            key = msg["idempotency_key"]
            inserted = self.db.execute(
                "INSERT INTO pending(id,body,checksum) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
                (key, body, fingerprint(body)))
            if not inserted.rowcount and self.db.execute(
                    "SELECT body,checksum FROM pending WHERE id=?", (key,)
            ).fetchone() != (body, fingerprint(body)):
                raise ValueError("conflicting outbox event")
        if messages and self.db.execute("SELECT count(*) FROM pending").fetchone()[0] > self.limit:
            raise OverflowError("outbox full: drain and replay from last committed sample")

    def deliver(self, backend: Adapter, *, now: float | None = None, budget: int = 64,
                retries: int = 3, delay: float = 1.0) -> int:
        """At-least-once, oldest first. Retry on subsequent calls, never sleep here."""
        if self.background_active:
            raise RuntimeError("background delivery already owns dispatch")
        if getattr(type(backend), "requires_worker", False) is True:
            raise ValueError("operational delivery requires the background worker")
        now = time.time() if now is None else now
        if not (type(retries) is int and 0 <= retries <= 10 and type(budget) is int
                and 1 <= budget <= 10000 and _time(delay) and 0 < delay <= 60
                and _time(now) and math.isfinite(now)):
            raise ValueError("invalid delivery policy")
        try:
            return self._drain(backend, now, budget, retries, delay)
        except (sqlite3.Error, ValueError):
            self.sync_failure()
            LOG.error(encode({"event": "outbox_storage_failure"}))
            raise

    def sync_failure(self):
        self.failed = True

    def next_delivery(self, now):
        """Immutable head snapshot. Only the owner may select or complete rows."""
        row = self.db.execute("SELECT id,body,checksum,attempts,due FROM pending "
                              "WHERE dead=0 ORDER BY rowid LIMIT 1").fetchone()
        if row is None or row[4] > now:
            return None
        return self._checked_head(row)

    def _checked_head(self, row):
        key, body, checksum, attempts, _ = row
        if _checked(body, checksum)["idempotency_key"] != key:
            raise ValueError("outbox identity mismatch")
        self.stats["attempts"] += 1
        if attempts:
            self.stats["retries"] += 1
        return row

    def complete_delivery(self, row, ack, now, retries=3, delay=1.0):
        key, body, checksum, attempts, due = row
        current = self.db.execute(
            "SELECT id,body,checksum,attempts,due FROM pending WHERE id=? AND dead=0",
            (key,)).fetchone()
        if current != row or not self._eligible(key):
            self.stats["stale_results"] += 1
            return False, False
        if (not isinstance(ack, Ack) or type(ack.key) is not str or ack.key != key
                or type(ack.accepted) is not bool or type(ack.retryable) is not bool):
            self.stats["invalid_acks"] += 1
            ack = Ack(key, False)
        with self.db:
            if ack.accepted is True:
                self._on_receipt(key)
                self.db.execute("DELETE FROM pending WHERE id=?", (key,))
            else:
                dead = not ack.retryable or attempts >= retries
                self.db.execute("UPDATE pending SET attempts=?, due=?, dead=? WHERE id=?",
                                (attempts+1, now+delay*2**min(attempts, 10), dead, key))
        if ack.accepted:
            self.stats["acknowledged"] += 1
            return True, True
        self.stats["failures"] += 1
        self.stats["terminal" if dead else "deferred"] += 1
        if dead or self.stats["failures"] == 1:
            LOG.warning(encode({"event": "delivery_dead" if dead else "delivery_deferred",
                                "attempt": attempts+1}))
        return False, dead

    def _eligible(self, key):
        return True

    def _on_receipt(self, key):
        pass

    def _drain(self, backend, now, budget, retries, delay):
        total = 0
        for _ in range(budget):
            row = self.next_delivery(now)
            if row is None:
                break
            try:
                ack = backend.send(json.loads(row[1]))
            except Exception:
                self.stats["adapter_errors"] += 1
                ack = Ack(row[0], False)
            accepted, advance = self.complete_delivery(row, ack, now, retries, delay)
            total += accepted
            if not advance:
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
