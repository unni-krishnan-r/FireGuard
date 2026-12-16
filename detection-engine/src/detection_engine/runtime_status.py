"""Opt-in synthetic status. Only immutable snapshots cross the thread boundary."""
from contextlib import closing
import logging
from queue import Empty, Full, Queue
from threading import Event, Thread, get_ident
from time import monotonic, time

INTERVAL = 15
TTL = 35
SCHEMA = "fireguard.status.v1"
LOG = logging.getLogger("fireguard")


def snapshot(rt, now):
    binding = rt.cfg.binding
    if not binding:
        raise ValueError("registration required")
    h = rt.health()
    running = h["status"] == "running"
    rooms = rt.monitor.rooms
    acquisition = "unknown"
    if not running:
        acquisition = "unavailable"
    elif rt.connection in ("disconnected", "exhausted"):
        acquisition = "disconnected"
    elif rt.connection == "receiving":
        acquisition = "healthy" if (len(rooms) == len(binding.rooms) and
                                     all(r.health == "HEALTHY" for r in rooms.values())) else "degraded"
    storage = "unavailable" if not running else "degraded" if h["sync_error"] else "healthy"
    if not rt.delivery or rt.delivery.closed or not running:
        sync = "unavailable"
    elif h["sync_paused"] in ("unavailable", "deadline"):
        sync = "disconnected"
    elif h["sync_degraded"] or h["pending"]:
        sync = "degraded"
    elif h["delivery"].get("acknowledged"):
        sync = "healthy"
    else:
        sync = "unknown"
    detection = "unavailable" if not running else "healthy" if rt.counts["processed"] else "unknown"
    return dict(schema=SCHEMA, binding=binding.public(), detection=detection,
                acquisition=acquisition, sync=sync, storage=storage,
                pending=h.get("pending"), deferred=h.get("deferred"), dead=h.get("dead"),
                updated_ms=int(now*1000), expires_ms=int(now*1000)+TTL*1000)


def adapter(binding):
    from .firestore_emulator import FirestoreEmulator
    return FirestoreEmulator(binding.source, binding=binding)


class StatusPublisher:
    """Owner calls poll after processing and on idle heartbeats. No durable status backlog."""
    def __init__(self, runtime, *, factory=adapter, commission=None, emulator_budget=None):
        binding = runtime.cfg.binding
        if not binding:
            raise ValueError("bound status required")
        if emulator_budget is not None:
            if binding.environment != "synthetic":
                raise ValueError("operational override forbidden")
            from .firestore_emulator import FirestoreEmulator
            def factory(b):
                return FirestoreEmulator(b.source, binding=b, budget=emulator_budget)
        if binding.environment != "synthetic":
            from .operational import Commission
            if not isinstance(commission, Commission) or commission.binding != binding:
                raise ValueError("operational status is disabled")
            commission.validate()
            factory = commission.status_writer
        self.rt = runtime
        self.owner = get_ident()
        self.next = 0
        self.requests = Queue(1)
        self.stop = Event()
        self.sent = self.failures = 0
        self.thread = Thread(target=self._run, args=(factory, binding), daemon=True,
                             name="runtime-status")
        self.thread.start()

    def poll(self):
        if self.owner != get_ident() or self.stop.is_set():
            raise RuntimeError("inactive status owner")
        now = monotonic()
        if now < self.next:
            return False
        self.next = now + INTERVAL
        try:
            self.requests.put_nowait(snapshot(self.rt, time()))
            return True
        except Full:
            return False
        except Exception:
            LOG.warning("runtime_status_sample_unavailable")
            return False

    def _run(self, factory, binding):
        while not self.stop.is_set():
            try:
                data = self.requests.get(timeout=.1)
            except Empty:
                continue
            if data["expires_ms"] <= time()*1000:
                continue
            try:
                with closing(factory(binding)) as sdk:
                    sdk.publish(data)
                self.sent += 1
            except Exception:
                self.failures += 1
                LOG.warning("runtime_status_publication_failed")

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2.5)
