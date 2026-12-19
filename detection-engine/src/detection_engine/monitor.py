"""Backend-independent streaming state machine. No wall clock or scenario inputs."""
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite

from .baseline import Baseline
from .continuity import History, Tracker
from .contract import MOD, Event, Kind, Reading, Source
from .features import Features, Window
from .fusion import Evidence, Fusion, Health, Severity, fuse
from .recovery import Recovery
from .settings import Polarity, Sensor, Settings


@dataclass(frozen=True, slots=True)
class Transition:
    transition_id: str
    incident_id: str | None
    action: str
    source: Source
    room: str
    at_s: float
    seq: int | None
    previous: Severity
    severity: Severity
    previous_health: Health
    health: Health
    reasons: tuple[str, ...]
    contributors: tuple[Sensor, ...]
    evidence: tuple[Evidence, ...]
    config_version: str
    baseline_ready: bool


@dataclass(frozen=True, slots=True)
class Snapshot:
    severity: Severity
    health: Health
    incident_id: str | None
    reasons: tuple[str, ...]
    features: dict[Sensor, Features]
    fusion: Fusion | None
    transition: Transition | None
    baseline_ready: bool
    learned: bool = False


def _id(*parts: object) -> str:
    return sha256(repr(parts).encode("utf8")).hexdigest()[:24]


class RoomState:
    def __init__(self, source: Source, room: str, cfg: Settings, start: float):
        self.source, self.room, self.cfg = source, room, cfg
        self.baseline = Baseline(cfg)
        self.window = Window(cfg)
        self.start = self.clock = start
        self.last: float | None = None
        self.severity = Severity.UNKNOWN
        self.health = Health.STARTUP
        self.incident: str | None = None
        self.streaks: dict[Sensor, int] = {}
        self.clear_count = 0
        self.recovery = Recovery()
        self.sensor_faults = ()

    def break_run(self):
        self.recovery.interrupt()
        self.window = Window(self.cfg)
        self.streaks.clear()
        self.clear_count = 0

    def decide(self, result: Fusion, can_clear: bool, *, exchange=None) -> tuple[Severity, list[str]]:
        cfg = self.cfg
        self.streaks = {s: min(cfg.persistence, self.streaks.get(s, 0) + 1)
                        for s in result.contributors}
        sustained = sum(count >= cfg.persistence for count in self.streaks.values())
        if result.critical:
            candidate = Severity.CRITICAL
        elif sustained >= cfg.corroboration:
            candidate = Severity.WARNING
        elif sustained:
            candidate = Severity.WATCH
        else:
            candidate = None

        if candidate:
            self.recovery.interrupt()
            self.clear_count = 0
            if self.severity == Severity.CRITICAL or (
                    self.severity == Severity.WARNING and candidate == Severity.WATCH):
                return self.severity, ["PEAK_HELD"]
            return candidate, ["IMMEDIATE" if result.critical else "PERSISTENT"]

        if self.incident:
            clean = can_clear and not result.contributors and not result.holding
            if not clean:
                self.recovery.interrupt()
            self.clear_count = min(cfg.recovery, self.clear_count + 1) if clean else 0
            if self.clear_count < cfg.recovery:
                return self.severity, ["RECOVERY_PENDING" if clean else "ACTIVE_HELD"]
            if exchange is not None and not self.recovery.qualify(self.incident, self.severity, *exchange):
                return self.severity, ["RECOVERY_PROVISIONAL"]
            self.clear_count = 0
            reasons = ["RECOVERED"]
            if exchange is not None:
                reasons.append("RECOVERY_CORROBORATED")
            return (Severity.NORMAL if self.baseline.ready else Severity.UNKNOWN), reasons
        if result.contributors:
            return Severity.UNKNOWN, ["PERSISTENCE_PENDING"]
        if not can_clear or result.holding or not self.baseline.ready:
            return Severity.UNKNOWN, ["INSUFFICIENT_EVIDENCE"]
        return Severity.NORMAL, []

    def publish(self, at: float, seq: int | None, severity: Severity, health: Health,
                reasons: list[str], features: dict[Sensor, Features], result: Fusion | None,
                learned: bool = False) -> Snapshot:
        transition = None
        if (severity, health) != (self.severity, self.health):
            action = "health" if self.severity == severity else "state"
            if severity in (Severity.WATCH, Severity.WARNING, Severity.CRITICAL):
                if self.incident is None:
                    action = "open"
                    self.incident = _id(self.cfg.version, self.source, self.room, at, seq)
                elif severity != self.severity:
                    action = "escalate"
            elif self.incident:
                action = "close"
            transition = Transition(
                _id(self.cfg.version, self.source, self.room, at, seq, severity, health, action),
                self.incident, action, self.source, self.room, at, seq,
                self.severity, severity, self.health, health, tuple(reasons),
                result.contributors if result else (), result.evidence if result else (),
                self.cfg.version, self.baseline.ready)
            if action == "close":
                self.incident = None
        self.clock, self.severity, self.health = at, severity, health
        return Snapshot(severity, health, self.incident, tuple(reasons), features, result,
                        transition, self.baseline.ready, learned)


class Monitor:
    """One ordered consumer. Fail explicitly at capacity rather than evicting alarms."""

    def __init__(self, cfg: Settings = Settings()):
        self.cfg = cfg
        self.rooms: dict[tuple[Source, str], RoomState] = {}
        self.tracker = Tracker(capacity=cfg.capacity)

    def _room(self, source: Source, room: str, at: float) -> RoomState:
        if not isfinite(at) or at < 0:
            raise ValueError("expected finite non-negative elapsed seconds")
        key = source, room
        if key not in self.rooms:
            if len(self.rooms) >= self.cfg.capacity:
                raise OverflowError("monitor room capacity exhausted")
            self.rooms[key] = RoomState(source, room, self.cfg, at)
        return self.rooms[key]

    def tick(self, source: Source, room: str, at: float) -> Snapshot | None:
        """Caller advances expected rooms on silence, including before first contact."""
        state = self._room(source, room, at)
        if at < state.clock:
            return None
        state.clock = at
        age = at - (state.last if state.last is not None else state.start)
        if age < self.cfg.stale_s:
            return None
        health = Health.OFFLINE if age >= self.cfg.offline_s else Health.STALE
        if state.health == health:
            return None
        state.break_run()
        reasons = ["TELEMETRY_" + health.name]
        if state.incident:
            reasons.append("ACTIVE_HELD")
        return state.publish(at, None, state.severity if state.incident else Severity.UNKNOWN,
                             health, reasons, {}, None)

    def _invalid(self, state: RoomState, r: Reading, at: float, *, ordered=False) -> Snapshot | None:
        # Never advance the accepted high-water mark with a corrupt measurement.
        # Independently valid siblings can still carry immediate critical evidence.
        history = self.tracker.histories.get((r.source, r.room))
        if not ordered and history and not 0 < (r.seq - history.head) % MOD < MOD // 2:
            return None
        state.break_run()
        state.last = at
        features = Window(self.cfg).push(r, at)
        result = fuse(features, state.baseline, self.cfg)
        reasons = [*result.reasons, "INVALID_RECORD", "BASELINE_REJECTED"]
        if result.critical:
            severity = Severity.CRITICAL
        elif state.incident:
            severity = state.severity
            reasons.append("ACTIVE_HELD")
        else:
            severity = Severity.UNKNOWN
        return state.publish(at, r.seq, severity, Health.DEGRADED, reasons, features, result)

    def observe(self, event: Event, at: float, *, verified_order=None, review_hold=False,
                requested_at=None) -> Snapshot | None:
        """Accept decoded records at strictly increasing per-room sample times."""
        r = event.reading
        if r is None or event.kind not in (Kind.ACCEPTED, Kind.INVALID):
            return None
        state = self._room(r.source, r.room, at)
        if at < state.clock or (state.last is not None and at <= state.last):
            return None
        if verified_order is None:
            if event.kind == Kind.INVALID:
                return self._invalid(state, r, at)
            status, gap = self.tracker.observe(r.source, r.room, r.seq)
        else:
            # FG3 has already established strict transport order, including invalid
            # measurements. Its received cursor is distinct from learning eligibility.
            status, gap = verified_order
            self.tracker.histories[r.source, r.room] = History(r.seq, {r.seq})
            # FG3 reference lifetime is governed by authenticated provenance.
            # Invalid channels clear their own feature windows. Valid siblings still vote.
        if status in ("duplicate", "out_of_order", "late_fill"):
            return None
        cfg = self.cfg
        restart = status == "possible_restart"
        after_silence = state.health in (Health.STALE, Health.OFFLINE) or (
            state.last is not None and at - state.last >= cfg.stale_s)
        interrupted = bool(gap or restart or status == "verified_restart" or after_silence)
        if interrupted:
            state.break_run()
        if restart:
            state.baseline.reset()
        state.last = at
        features = state.window.push(r, at)
        result = fuse(features, state.baseline, cfg)
        reasons = [*result.reasons]
        if status not in ("first", "next"):
            reasons.append(status.upper())
        if after_silence:
            reasons.append("COMMUNICATION_RESTORED")
        if not state.baseline.ready:
            reasons.append("BASELINE_LEARNING")
        healthy = (all(x.usable for x in features.values())
                   and cfg.polarity != Polarity.UNKNOWN)
        exchange = None
        if verified_order is not None:
            from .sensor_health import assess
            requested = at if requested_at is None else requested_at
            if not isfinite(requested) or not 0 <= requested <= at:
                raise ValueError("invalid challenge time")
            exchange = at, requested
            state.sensor_faults = assess(features, result, cfg)
            reasons.extend(x for x in state.sensor_faults if x not in reasons)
            if event.kind == Kind.INVALID:
                reasons.append("INVALID_RECORD")
            healthy = healthy and not state.sensor_faults and event.kind != Kind.INVALID
        if not healthy:
            health = Health.DEGRADED
        elif interrupted:
            health = Health.RECOVERING
        elif not state.baseline.ready:
            health = Health.STARTUP
        else:
            health = Health.HEALTHY

        eligible = state.baseline.eligible(features)
        if not eligible:
            reasons.append("BASELINE_REJECTED")
        if review_hold:
            reasons.append("CRITICAL_EVIDENCE_UNRESOLVED")
            health = Health.DEGRADED
        can_clear = healthy and eligible and not interrupted and not review_hold
        continuation = None
        if exchange is not None:
            continuation = state.recovery.continuation(
                can_clear and not result.contributors and not result.holding, exchange[1])
        severity, decision = state.decide(result, can_clear, exchange=exchange)
        if continuation:
            state.incident, peak = continuation
            # Publish a continuation under the previous identity, never a second open.
            severity = max((severity, peak), key=lambda x: (
                Severity.UNKNOWN, Severity.NORMAL, Severity.WATCH, Severity.WARNING, Severity.CRITICAL).index(x))
            state.clear_count = 0
            decision = ["INCIDENT_CONTINUED"]
        if state.recovery.candidate is not None and healthy and can_clear:
            health = Health.RECOVERING
        reasons.extend(decision)
        # Freeze on the first candidate, not just after persistence. No self-scoring.
        freeze = bool(interrupted or state.incident or result.evidence or review_hold
                      or (exchange is not None and (not healthy or state.recovery.link)))
        learned = state.baseline.update(features, at, freeze=freeze)
        return state.publish(at, r.seq, severity, health, reasons, features, result, learned)
