"""Ordered single-consumer runtime. Synthetic and local-file operation only in the CLI."""
from collections import Counter, deque
from contextlib import closing
from dataclasses import dataclass
import logging
from pathlib import Path
from time import perf_counter, monotonic
from typing import Iterable, Iterator

import psutil

from .advisory import Advisor, load
from .contract import Event, Kind, Source, Values, parse_line, validate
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

    def __post_init__(self):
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


@dataclass(frozen=True)
class Input:
    source: Source
    at: float
    event: Event | None = None
    silent_room: str | None = None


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
                  *, opener, clock=monotonic, origin: float = 0) -> Iterator[Input]:
    """Dependency-injected future adapter. No physical opener exposed in the CLI."""
    from datetime import UTC, datetime
    start = clock()
    framer = Framer()
    with closing(serial_chunks(port, cfg.baud, cfg.timeout, cfg.retries,
                               opener=opener, heartbeat=True)) as chunks:
        for chunk in chunks:
            at = origin + clock() - start
            if chunk is None:
                for err in framer.finish():
                    yield Input(source, at, err)
                yield Input(source, at, Event(Kind.DISCONNECT))
            else:
                for raw in framer.feed(chunk):
                    item = parse_line(raw) if isinstance(raw, str) else raw
                    event = validate(item, source, datetime.now(UTC)) if isinstance(item, Values) else item
                    yield Input(source, origin + clock() - start, event)
            for room in rooms:
                yield Input(source, origin + clock() - start, silent_room=room)


class Runtime:
    """Lossless producer backpressure. Fail closed on capacity/storage failures."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.monitor = Monitor(cfg.settings)
        self.queue = deque()
        self.counts = Counter()
        self.closed = self.failed = False
        self.store = Store(cfg.database, self.monitor, cfg.outbox_limit) if cfg.database else None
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
        self.advisor = Advisor(model)

    def __enter__(self):
        self._ready()
        LOG.info(encode({"event": "startup", "requested": self.cfg.mode,
                         "effective": "hybrid" if self.advisor.model else "rule"}))
        return self

    def __exit__(self, exc_type, *_):
        try:
            if not self.failed and exc_type in (None, KeyboardInterrupt):
                self.flush()
        finally:
            self.closed = True
            if self.store:
                self.store.close()
            LOG.info(encode({"event": "shutdown", "counters": self.counts}))

    def _ready(self):
        if self.closed or self.failed:
            raise RuntimeError("runtime closed or failed")

    def submit(self, item: Input) -> bool:
        self._ready()
        if len(self.queue) >= self.cfg.queue_size:
            self.counts["backpressure"] += 1
            return False
        self.queue.append(item)
        self.counts["queue_peak"] = max(self.counts["queue_peak"], len(self.queue))
        return True

    def consume(self, inputs: Iterable[Input], *, immediate: bool = False):
        with closing(iterate(inputs)) as iterator:
            for item in iterator:
                if not self.submit(item):
                    self.flush()
                    self.submit(item)
                if immediate:
                    self.flush()
            self.flush()

    def consume_serial(self, port: str, source: Source, rooms: tuple[str, ...], *, opener,
                       clock=monotonic, origin=0.0):
        """Flush each serial record or heartbeat before waiting for more bytes."""
        self.consume(serial_inputs(self.cfg, port, source, rooms, opener=opener,
                                   clock=clock, origin=origin), immediate=True)

    def flush(self):
        while self.queue:
            self.process(self.queue.popleft())

    def process(self, item: Input):
        self._ready()
        try:
            return self._process(item)
        except Exception:
            self.failed = True
            LOG.error(encode({"event": "runtime_stopped", "reason": "processing_or_capacity_error"}))
            raise

    def _process(self, item: Input):
        event = item.event
        reading = event.reading if event else None
        self.counts["inputs"] += 1
        if event:
            self.counts[event.kind.value] += 1
            if not reading:
                return None
            if reading.source != item.source:
                raise ValueError("source mismatch")
            key = item.source, reading.room
            snap = self.monitor.observe(event, item.at)
        elif item.silent_room:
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
        if self.store:
            state = self.monitor.rooms[key]
            sample = bool(reading and self.cfg.telemetry_every and
                          reading.seq % self.cfg.telemetry_every == 0)
            messages = list(envelopes(state, snap, reading, advice,
                                      getattr(self.advisor.model, "pin", None), sample))
            self.store.commit(self.monitor, key, messages)
        return snap, advice

    def health(self):
        values = self.monitor.rooms.values()
        return dict(notice=NOTICE, requested=self.cfg.mode,
                    effective="hybrid" if self.advisor.model else "rule",
                    inference_failures=self.advisor.failures, counters=dict(self.counts),
                    rooms=len(values), active=sum(bool(s.incident) for s in values),
                    health=dict(Counter(s.health for s in values)),
                    queue_depth=len(self.queue), **(self.store.counts() if self.store else {}))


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
