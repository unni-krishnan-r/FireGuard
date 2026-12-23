"""Verified receipt projection shared by isolated local, emulator and commissioned sessions."""
import hmac
import json
import time

from .background import BackgroundDelivery
from .delivery import encode
from .proof import DEADLINE, mac
from .proof_store import ProofStore
from .restart import RestartRuntime
from .runtime_status import StatusPublisher


class ReceiptStore(ProofStore):
    profile = "fg3-emulator-v1"
    domain = b"FG3 emulator receipt v1\0"

    def __init__(self, *args, policy, **kwargs):
        super().__init__(*args, policy=policy + (self.profile,), **kwargs)

    def _initialize(self):
        super()._initialize()
        self.db.execute("ALTER TABLE pending ADD COLUMN fg3_seal TEXT")

    def _event_seal(self, room, body):
        data = encode([self.context, body]).encode()
        return mac(self.keys[room], self.domain + data).hex()

    def _stage(self, messages):
        room = self._committing_room
        state = self.monitor.rooms[self.binding.source, room]
        verified = None
        if self.staged:
            sample, _ = self.staged
            if not sample.authentic or sample.room != room or state.last != state.clock:
                raise ValueError("invalid FG3 observation")
            verified = time.time_ns() // 1_000_000
        for msg in messages:
            # Silence can change health, but cannot establish or renew verification.
            if msg["room"] != room or (verified is None and (
                    msg["kind"] not in ("health", "severity") or state.health not in ("STALE", "OFFLINE"))):
                raise ValueError("invalid FG3 event origin")
            msg["payload"]["fg3"] = dict(verified_ms=verified)
            if self.binding.relay:
                msg["payload"]["fg3"]["transport"] = self.transport
            if msg["kind"] == "telemetry":
                # A verified first sample or post-restart state may have no transition.
                msg["payload"]["fg3"].update(
                    severity=state.severity, health=state.health, incident=state.incident,
                    stale_ms=int(state.cfg.stale_s*1000), faults=state.sensor_faults,
                    recovery=state.recovery.status())
        counts = super()._stage(messages)
        # Local seals never leave SQLite. Commit them with the cursor and decision.
        for msg in messages:
            self.db.execute("UPDATE pending SET fg3_seal=? WHERE id=?",
                            (self._event_seal(room, encode(msg)), msg["idempotency_key"]))
        return counts

    def _verify_event(self, body, seal):
        room = json.loads(body).get("room")
        if (type(room) is not str or room not in self.keys or type(seal) is not str or not seal.isascii()
                or not hmac.compare_digest(seal, self._event_seal(room, body))):
            raise ValueError("damaged FG3 " + ("emulator " if self.binding.source.synthetic else "") + "receipt")

    def _validate_storage(self):
        super()._validate_storage()
        for body, seal in self.db.execute("SELECT body,fg3_seal FROM pending"):
            self._verify_event(body, seal)

    def dispatch_batch(self, now, limit, transitions_only):
        rows = super().dispatch_batch(now, limit, transitions_only)
        for key, body, *_ in rows:
            seal, = self.db.execute("SELECT fg3_seal FROM pending WHERE id=?", (key,)).fetchone()
            self._verify_event(body, seal)
        return rows


class ReceiptStatus(StatusPublisher):
    def __init__(self, runtime, *, commission=None):
        super().__init__(runtime, commission=commission)
        self.next = time.monotonic()

    def poll(self):
        # Automatic polling runs on both halves of each exchange. Avoid repeatedly
        # sampling just the challenge, but never wait indefinitely for a reply.
        if self.rt.gate.pending and time.monotonic() < self.next + DEADLINE:
            return False
        return super().poll()


class ReceiptDelivery(BackgroundDelivery):
    """Only transient transport holds auto-resume, within the original attempt limit."""
    delay = 1
    retry_at = None

    def poll(self):
        if self.retry_at is not None and time.monotonic() >= self.retry_at:
            self.retry_at = None
            if self.paused in ("deadline", "unavailable", "service") and self.remaining:
                self.resume()
        before = self.completed
        super().poll()
        if self.completed > before:
            self.delay = 1
        if self.paused in ("deadline", "unavailable", "service") and self.retry_at is None and self.remaining:
            self.retry_at = time.monotonic() + self.delay
            self.delay = min(30, 2*self.delay)


class _LocalStore(ReceiptStore):
    profile = "fg3-local-view-v1"
    domain = b"FG3 local receipt v1\0"


class _CommissionedStore(ReceiptStore):
    transport = "usb"
    profile = "fg3-commissioned-v1"
    domain = b"FG3 commissioned receipt v1\0"


class LocalViewerRuntime(RestartRuntime):
    """Unpinned physical session. Generic export remains disabled."""
    _proof_store = _LocalStore

    def __init__(self, cfg, keys, *, reviewers=None):
        if not cfg.binding or cfg.binding.environment != "operational" or cfg.telemetry_every != 1:
            raise ValueError("operational full telemetry required")
        super().__init__(cfg, keys, reviewers=reviewers)


class CommissionedRuntime(LocalViewerRuntime):
    """An independently pinned session. Only the existing Commission can enable delivery."""
    _proof_store = _CommissionedStore
    _requires_destination = True

    def start_commissioned(self, plan, *, attempts, rate):
        from .operational import Commission
        self._ready()
        if (type(plan) is not Commission or self.cfg.binding != plan.binding or
                self.delivery or self.publisher):
            raise ValueError("invalid FG3 commissioning scope")
        plan.validate()
        self.delivery = ReceiptDelivery(self.store, plan.event_writer, budget=attempts, rate=rate)
        try:
            self.publisher = ReceiptStatus(self, commission=plan)
        except BaseException:
            self.delivery.close()
            raise
        return self.delivery, self.publisher
