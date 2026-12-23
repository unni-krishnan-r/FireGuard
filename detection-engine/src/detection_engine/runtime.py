"""Ordered single-consumer runtime. Synthetic and local-file operation only in the CLI."""
from collections import Counter, deque
from contextlib import closing
from dataclasses import dataclass
import logging
import sqlite3
from pathlib import Path
from time import perf_counter, monotonic
from typing import Iterable, Iterator

import psutil

from .advisory import Advisor, REVIEW_POLICIES, load
from .binding import Binding
from .contract import ROOM, Event, Kind, Source, Values, parse_line, validate
from .corpus import NOTICE
from .delivery import Store, encode, envelopes
from .monitor import Monitor
from .pipeline import retained_bytes
from .scenarios import Plan, samples
from .settings import Polarity, Settings
from .sources import serial_chunks
from .stream import Framer, decode

LOG = logging.getLogger("fireguard")


@dataclass(frozen=True)
class Config:
    mode: str = "rule"
    model: Path | None = None
    trusted_sha256: str = ""
    database: Path | None = None
    settings: Settings = Settings()
    queue_size: int = 64
    outbox_limit: int = 10000
    telemetry_every: int = 0
    baud: int = 115200
    timeout: float = 1
    retries: int = 3
    continuity: bool = False
    review_policy: str = "original"
    binding: Binding | None = None
    protect_telemetry: bool = False

    def __post_init__(self):
        if type(self.protect_telemetry) is not bool:
            raise ValueError("invalid telemetry policy")
        if self.binding is not None and (not isinstance(self.binding, Binding) or not self.continuity):
            raise ValueError("session binding requires v2 continuity")
        if type(self.continuity) is not bool or self.continuity and self.database is None:
            raise ValueError("continuity requires a checkpoint")
        if self.review_policy not in REVIEW_POLICIES:
            raise ValueError("invalid review policy")
        if self.mode not in ("rule", "hybrid") or not isinstance(self.settings, Settings):
            raise ValueError("invalid runtime mode or settings")
        for n, low, high in ((self.queue_size, 1, 4096), (self.outbox_limit, 4, 1000000),
                             (self.telemetry_every, 0, 1000000), (self.retries, 0, 10),
                             (self.baud, 1, 4000000)):
            if type(n) is not int or not low <= n <= high:
                raise ValueError("configuration outside bounds")
        if type(self.timeout) not in (float, int) or not 0 < self.timeout <= 60:
            raise ValueError("invalid timeout")
        if any(p is not None and not isinstance(p, Path) for p in (self.model, self.database)):
            raise ValueError("expected local paths")
        if (self.settings.capacity > 4096 or self.settings.window_count > 4096
                or self.settings.baseline_count > 4096):
            raise ValueError("runtime history or room limit excessive")
        if self.database is not None:
            if (not self.database.name or self.database.name == ":memory:"
                    or self.database.is_dir() or
                    (self.model and self.database.resolve() == self.model.resolve())):
                raise ValueError("invalid checkpoint path")


@dataclass(frozen=True)
class Input:
    source: Source
    at: float
    event: Event | None = None
    silent_room: str | None = None
    raw: str | None = None


def synthetic(plan: Plan) -> Iterator[Input]:
    src = Source("synthetic:" + plan.run_id, True)
    for row in samples(plan):
        if row.delivered:
            event, = decode(src, (row.raw.encode("ascii"),))
            yield Input(src, row.acquisition_s, event)
        else:
            yield Input(src, row.acquisition_s, silent_room=row.room)


def replay_file(path: Path, interval: float = 2, *, source: Source) -> Iterator[Input]:
    """CSV replay has an assumed per-room cadence. No time or loss is inferred from seq."""
    if not 0 < interval < float("inf"):
        raise ValueError("invalid replay interval")
    clocks = {}
    with path.open("rb") as f:
        for event in decode(source, iter(lambda: f.read(4096), b"")):
            at = 0.0
            if event.reading:
                room = event.reading.room
                if room not in clocks and len(clocks) >= 4096:
                    raise OverflowError("replay room limit")
                at = clocks.get(room, 0.0)
                clocks[room] = at + interval
            yield Input(source, at, event)


def serial_inputs(cfg: Config, port: str, source: Source, rooms: tuple[str, ...],
                  *, opener, clock=monotonic, origin: float = 0, delay=.5,
                  status=None, outbound=None) -> Iterator[Input]:
    """One reader. Keep framing boundaries separate from serial timeouts."""
    from datetime import UTC, datetime
    if (len(rooms) > cfg.settings.capacity or len(set(rooms)) != len(rooms)
            or any(not ROOM.fullmatch(r) or len(r) > 15 for r in rooms)):
        raise ValueError("invalid expected rooms")
    start = clock()
    framer = Framer()
    watched = dict.fromkeys(rooms)
    link = "closed"

    def update(reason):
        nonlocal link
        link = reason
        if status:
            status(reason)

    with closing(serial_chunks(port, cfg.baud, cfg.timeout, cfg.retries,
                               opener=opener, heartbeat=True, delay=delay, status=update,
                               outbound=outbound)) as chunks:
        for chunk in chunks:
            at = origin + clock() - start
            if chunk is None:
                for err in framer.finish():
                    yield Input(source, at, err)
                yield Input(source, at, Event(Kind.DISCONNECT, link))
            else:
                for raw in framer.feed(chunk):
                    if outbound and isinstance(raw, str) and raw.startswith("DATA3,"):
                        yield Input(source, origin + clock() - start, Event(Kind.DIAGNOSTIC, "FG3"),
                                    raw=raw)
                        continue
                    item = parse_line(raw) if isinstance(raw, str) else raw
                    event = validate(item, source, datetime.now(UTC)) if isinstance(item, Values) else item
                    if not outbound and event.reading and len(watched) < cfg.settings.capacity:
                        watched[event.reading.room] = None
                    # Only a validated DATA grammar and compatible room can be
                    # retained. Never copy arbitrary device console text.
                    yield Input(source, origin + clock() - start, event,
                                raw=raw if event.reading else None)
            for room in watched:
                yield Input(source, origin + clock() - start, silent_room=room)


class Runtime:
    """Lossless producer backpressure. Fail closed on capacity/storage failures."""

    _proof_store = None

    def __init__(self, cfg: Config, *, _proof_keys=None, _reviewers=None):
        self.cfg = cfg
        self.monitor = Monitor(cfg.settings)
        self.queue = deque()
        self.counts = Counter()
        self.closed = self.failed = False
        self.delivery = None
        self.publisher = None
        self.failure = None
        self.connection = "idle"
        model = None
        if cfg.mode == "hybrid":
            try:
                # Capacity alone does not change the model's feature semantics.
                if not cfg.model or cfg.settings != Settings(
                        polarity=Polarity.FALLING, capacity=cfg.settings.capacity):
                    raise ValueError("missing model or incompatible feature settings")
                model = load(cfg.model, cfg.trusted_sha256)
            except (ValueError, OSError, TypeError):
                self.counts["load_fallback"] += 1
                LOG.warning(encode({"event": "model_fallback", "reason": "untrusted_or_unavailable"}))
        self.advisor = Advisor(model, cfg.review_policy)
        # Acquire the database last so earlier initialization failures own no handles.
        try:
            store = Store
            if cfg.continuity:
                from .outbox_v2 import ContinuityStore
                store = ContinuityStore
            options = {"binding": cfg.binding} if cfg.binding else {}
            if _proof_keys is not None:
                from .proof_store import ProofStore
                store = self._proof_store or ProofStore
                policy = (cfg.mode, cfg.review_policy, model.pin if model else None, cfg.telemetry_every)
                options.update(keys=_proof_keys, reviewers=_reviewers,
                               policy=policy + ((True,) if cfg.protect_telemetry else ()))
            self.store = store(cfg.database, self.monitor, cfg.outbox_limit, **options) if cfg.database else None
        except Exception:
            LOG.error(encode({"event": "checkpoint_startup_failed"}))
            raise

    def __enter__(self):
        self._ready()
        LOG.info(encode({"event": "startup", "requested": self.cfg.mode,
                         "restored_rooms": len(self.monitor.rooms),
                         "restored_active": sum(bool(s.incident) for s in self.monitor.rooms.values()),
                         "review_policy": self.cfg.review_policy,
                         "effective": "hybrid" if self.advisor.model else "rule"}))
        return self

    def __exit__(self, exc_type, *_):
        try:
            if (not self.failed and not (self.store and self.store.failed)
                    and exc_type in (None, KeyboardInterrupt)):
                self.flush()
        finally:
            self.closed = True
            try:
                if self.publisher:
                    self.publisher.close()
                if self.delivery:
                    self.delivery.close()
            finally:
                if self.store:
                    self.store.close()
            LOG.info(encode({"event": "shutdown", "counters": self.counts,
                             "undrained": len(self.queue), "reason": self.failure}))

    def start_delivery(self, factory, *, budget, rate=3, shutdown=2.5):
        """Opt in to an isolated worker. Poll it during idle periods too."""
        from .background import BackgroundDelivery
        self._ready()
        binding = self.cfg.binding
        def checked_factory():
            adapter = factory()
            if getattr(adapter, "binding", None) != binding:
                if hasattr(adapter, "close"):
                    adapter.close()
                raise ValueError("adapter binding mismatch")
            return adapter
        self.delivery = BackgroundDelivery(self.store, checked_factory, budget=budget,
                                           rate=rate, shutdown=shutdown)
        return self.delivery

    def start_status(self, *, commission=None, emulator_budget=None):
        from .runtime_status import StatusPublisher
        self._ready()
        if self.publisher:
            raise ValueError("status already started")
        self.publisher = StatusPublisher(self, commission=commission, emulator_budget=emulator_budget)
        return self.publisher

    def _ready(self):
        if self.closed or self.failed or (self.store and self.store.failed):
            raise RuntimeError("runtime closed or failed")

    def submit(self, item: Input) -> bool:
        self._ready()
        if len(self.queue) >= self.cfg.queue_size:
            self.counts["backpressure"] += 1
            if self.counts["backpressure"] == 1:
                LOG.info(encode({"event": "queue_full", "capacity": self.cfg.queue_size}))
            return False
        self.queue.append(item)
        self.counts["queue_peak"] = max(self.counts["queue_peak"], len(self.queue))
        return True

    def consume(self, inputs: Iterable[Input], *, immediate: bool = False):
        self._ready()
        try:
            with closing(iterate(inputs)) as iterator:
                for item in iterator:
                    if not self.submit(item):
                        self.flush()
                        self.submit(item)
                    if immediate:
                        self.flush()
                self.flush()
        except BaseException:
            if not self.failed and not (self.store and self.store.failed):
                # The producer stopped between items. Preserve the accepted prefix.
                self.flush()
                self._fail("source_stopped")
            raise

    def consume_serial(self, port: str, source: Source, rooms: tuple[str, ...], *, opener,
                       clock=monotonic, origin=0.0):
        """Flush each serial record or heartbeat before waiting for more bytes."""
        self.consume(serial_inputs(self.cfg, port, source, rooms, opener=opener,
                                   clock=clock, origin=origin), immediate=True)
        self.connection = "exhausted"
        LOG.warning(encode({"event": "source_retries_exhausted"}))

    def _fail(self, reason):
        self.failed = True
        self.failure = reason
        LOG.error(encode({"event": "runtime_stopped", "reason": reason}))

    def flush(self):
        self._ready()
        while self.queue:
            self.process(self.queue[0])
            self.queue.popleft()

    def process(self, item: Input):
        self._ready()
        try:
            result = self._process(item)
            if self.cfg.continuity and result is not None and not self.delivery:
                try:
                    self.store.promote()
                except (sqlite3.Error, ValueError):
                    self.store.sync_failure()
                    LOG.error(encode(dict(event="promotion_failed", local_commit=True)))
            if self.delivery and not self.delivery.closed:
                self.delivery.poll()
            if self.publisher and not self.publisher.stop.is_set():
                self.publisher.poll()
            return result
        except BaseException as exc:
            # Never drain later rows against state mutated by an uncommitted sample.
            if not self.failed:
                self._fail("room_capacity" if isinstance(exc, OverflowError) else "processing_error")
            raise

    def _process(self, item: Input, *, verified_order=None, review_hold=False, requested_at=None):
        event = item.event
        reading = event.reading if event else None
        binding = self.cfg.binding
        if binding:
            room = reading.room if reading else item.silent_room
            if item.source != binding.source or (room is not None and room not in binding.rooms):
                self.counts["registration_rejected"] += 1
                LOG.warning(encode({"event": "unregistered_input"}))
                return None
        if type(item.at) not in (int, float) or not 0 <= item.at < float("inf"):
            raise ValueError("invalid elapsed time")
        if (not isinstance(item.source.name, str) or not 1 <= len(item.source.name) <= 256
                or type(item.source.synthetic) is not bool):
            raise ValueError("invalid source identity")
        self.counts["inputs"] += 1
        if event:
            self.counts[event.kind.value] += 1
            if event.kind == Kind.DISCONNECT:
                self.connection = "disconnected"
                LOG.warning(encode({"event": "source_disconnected"}))
            elif reading and self.connection != "receiving":
                self.connection = "receiving"
                LOG.info(encode({"event": "source_receiving"}))
            if event.kind in (Kind.INVALID, Kind.MALFORMED) and self.counts[event.kind.value] == 1:
                LOG.warning(encode({"event": "telemetry_quality", "kind": event.kind.value}))
            if not reading:
                return None
            if reading.source != item.source:
                raise ValueError("source mismatch")
            key = item.source, reading.room
            snap = self.monitor.observe(event, item.at, verified_order=verified_order,
                                        review_hold=review_hold, requested_at=requested_at)
        elif item.silent_room:
            if not ROOM.fullmatch(item.silent_room) or len(item.silent_room) > 15:
                raise ValueError("invalid heartbeat room")
            key = item.source, item.silent_room
            snap = self.monitor.tick(*key, item.at)
        else:
            raise ValueError("missing input")
        if snap is None:
            if reading:
                self.counts["ignored_temporal"] += 1
            return None
        if reading:
            self.counts["processed"] += 1
        failures = self.advisor.failures
        advice = self.advisor.advise(key, snap)
        if self.advisor.failures != failures:
            LOG.warning(encode({"event": "model_fallback", "reason": "inference_error"}))
        if advice.score is not None:
            self.counts["inferences"] += 1
        if advice.hybrid_review:
            self.counts["review_snapshots"] += 1
        if snap.transition:
            self.counts["transitions"] += 1
            self.counts[snap.transition.action] += 1
            if snap.health != snap.transition.previous_health:
                self.counts["health_" + snap.health.value] += 1
        if self.store:
            state = self.monitor.rooms[key]
            sample = bool(reading and self.cfg.telemetry_every and
                          reading.seq % self.cfg.telemetry_every == 0)
            if self.cfg.protect_telemetry:
                from .outbox_v2 import retain_sample
                sample = retain_sample(reading, snap, self.cfg.telemetry_every)
            messages = list(envelopes(state, snap, reading, advice,
                                      getattr(self.advisor.model, "pin", None), sample))
            try:
                self.store.commit(self.monitor, key, messages)
            except BaseException as exc:
                if isinstance(exc, sqlite3.Error):
                    self.counts["sqlite_full" if getattr(exc, "sqlite_errorcode", None)
                                == sqlite3.SQLITE_FULL else "sqlite_error"] += 1
                self._fail("outbox_capacity" if isinstance(exc, OverflowError) else "persistence_error")
                raise
            self.counts["commits"] += 1
            self.counts["envelopes"] += len(messages)
        return snap, advice

    def health(self):
        if self.failed or (self.store and self.store.failed):
            return dict(notice=NOTICE, status="failed", reason=self.failure or "outbox_storage",
                        persistence_failed=self.failure == "persistence_error" or bool(self.store and self.store.failed),
                        counters=dict(self.counts), queue_depth=len(self.queue))
        if self.closed:
            return dict(notice=NOTICE, status="closed", counters=dict(self.counts))
        values = self.monitor.rooms.values()
        storage = self.store.counts() if self.store else {}
        if self.cfg.continuity:
            storage = self.store.status()
            storage["sync_paused"] = self.delivery.paused if self.delivery else None
            if self.delivery:
                storage["dispatch"] = self.delivery.progress()
            if self.delivery and self.delivery.priority_only and not self.delivery.paused:
                storage["sync_paused"] = "priority_reserve"
            storage["sync_degraded"] |= bool(storage["sync_paused"])
            storage["persistence_failed"] = False
        return dict(notice=NOTICE, requested=self.cfg.mode,
                    status="running", source_state=self.connection,
                    delivery=dict(self.store.stats) if self.store else {},
                    review_policy=self.cfg.review_policy,
                    effective="hybrid" if self.advisor.model else "rule",
                    inference_failures=self.advisor.failures, counters=dict(self.counts),
                    rooms=len(values), active=sum(bool(s.incident) for s in values),
                    health=dict(Counter(s.health for s in values)),
                    queue_depth=len(self.queue), **storage)


def iterate(inputs):
    yield from inputs


def benchmark(cfg: Config, plan: Plan) -> dict:
    with Runtime(cfg) as engine:
        start = perf_counter()
        engine.consume(synthetic(plan))
        elapsed = perf_counter() - start
        summary = engine.health()
        process = psutil.Process().memory_info()
        return dict(summary, elapsed_s=elapsed,
                    records_per_s=engine.counts["processed"]/elapsed,
                    retained_monitor_bytes=retained_bytes(engine.monitor),
                    final_rss_bytes=process.rss,
                    peak_working_set_bytes=getattr(process, "peak_wset", None))
