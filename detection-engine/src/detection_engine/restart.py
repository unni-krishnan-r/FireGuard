"""Single-owner, local FG3 receiver. Only a completed exchange reaches detection."""
import logging
from math import isfinite
import sqlite3

from .baseline import Baseline
from .contract import Kind
from .delivery import encode
from .features import Window
from .fusion import fuse
from .proof import Gate, Observation, decode_frame
from .runtime import Input, Runtime
from .references import prepare_reference

LOG = logging.getLogger("fireguard")


class RestartRuntime(Runtime):
    _requires_destination = False

    def __init__(self, cfg, keys, *, reviewers=None):
        if (not cfg.binding or set(keys) != set(cfg.binding.rooms)
                or len(keys) > cfg.settings.capacity or bool(cfg.binding.destination) != self._requires_destination):
            raise ValueError("FG3 checkpoint destination mismatch")
        self.gate = Gate(keys)
        self.coverage = dict.fromkeys(keys, "unverified")
        self.outgoing = {}
        self.confirmed = None
        super().__init__(cfg, _proof_keys=self.gate.keys, _reviewers=reviewers)
        self.gate.session = self.store.session
        self.gate.heads.update(self.store.heads)

    def review_cards(self, room, after=""):
        self._ready()
        return self.store.review_cards(room, after)

    def review(self, payload):
        self._ready()
        try:
            return self.store.review(payload, self.gate.pending)
        except sqlite3.Error:
            self._fail("persistence_error")
            raise

    def start_delivery(self, *args, **kwargs):
        raise ValueError("FG3 export is disabled")

    def start_status(self, *args, **kwargs):
        raise ValueError("FG3 remote status is disabled")

    def requests(self):
        messages = tuple(self.outgoing.values())
        self.outgoing.clear()
        return messages

    def health(self):
        data = super().health()
        if data["status"] == "running":
            data["freshness"] = {
                room: dict(state=state, awaiting_proof=room in self.gate.pending,
                           unresolved_critical=self.store.unresolved(room))
                for room, state in self.coverage.items()}
            data["review_enabled"] = bool(self.store.reviewers)
            for room, details in data["freshness"].items():
                state = self.monitor.rooms.get((self.cfg.binding.source, room))
                link = state.recovery.link if state else None
                details.update(reference=self.store.reference_state[room],
                               recovery=state.recovery.status() if state else "none",
                               guarded_incident=link[0] if link else None,
                               guarded_peak=link[1] if link else None,
                               provisional_at=state.recovery.candidate if state else None,
                               sensor_faults=state.sensor_faults if state else (),
                               polarity=self.cfg.settings.polarity, proof_scope="at_response")
            data["guarded"] = sum(x["guarded_incident"] is not None for x in data["freshness"].values())
            data["coverage_degraded"] = any(
                x["state"] != "verified" or x["unresolved_critical"]
                or x["reference"] in ("expired", "clock_rollback", "invalid")
                or x["recovery"] != "none" or x["sensor_faults"]
                for x in data["freshness"].values())
        return data

    def _interrupt(self, room, reason):
        self.gate.pending.pop(room, None)
        self.outgoing.pop(room, None)
        self.coverage[room] = reason
        key = self.cfg.binding.source, room
        if key in self.monitor.rooms:
            self.monitor.rooms[key].break_run()
        self.advisor.streaks.pop(key, None)

    def _critical(self, event, at):
        settings = self.cfg.settings
        return fuse(Window(settings).push(event.reading, at), Baseline(settings), settings).critical

    def _preserve(self, room, raw, kind, at, critical):
        if critical:
            LOG.warning(encode(dict(event="critical_evidence", disposition=kind,
                                    room=room, at_s=at, confirmed=False)))
        try:
            self.store.preserve(room, raw, kind, at, critical)
        except (sqlite3.Error, ValueError):
            self._fail("persistence_error")
            raise

    def _process(self, item):
        self.confirmed = None
        at, event = item.at, item.event
        source = self.cfg.binding.source
        if item.source != source or not isfinite(at) or at < 0:
            raise ValueError("invalid FG3 source or time")
        if event is None:
            room = item.silent_room
            if room not in self.coverage:
                raise ValueError("unbound FG3 room")
            if self.gate.expire(room, at):
                self._interrupt(room, "proof_expired")
                self.counts["proof_expired"] += 1
            result = super()._process(item)
            state = self.monitor.rooms[source, room]
            if state.last is None or at - state.last >= self.cfg.settings.stale_s:
                self.coverage[room] = "unavailable"
            return result
        if event.kind == Kind.DISCONNECT:
            for room in self.coverage:
                self._interrupt(room, "disconnected")
            return super()._process(item)
        if event.reading:
            # DATA is never a fallback into live rule state.
            room = event.reading.room
            self.counts["legacy_unverified"] += 1
            if room in self.coverage:
                self._interrupt(room, "legacy_unverified")
                if self._critical(event, at):
                    self._preserve(room, item.raw or "legacy", "legacy", at, True)
            else:
                self.counts["registration_rejected"] += 1
            return None
        if event.reason != "FG3" or item.raw is None:
            return super()._process(item)
        try:
            frame = decode_frame(item.raw, source, self.gate.keys)
        except ValueError:
            self.counts["frame_rejected"] += 1
            LOG.warning(encode(dict(event="fg3_frame_rejected")))
            return None
        room = frame.room
        key = source, room
        state = self.monitor.rooms.get(key)
        if state and (at < state.clock or state.last is not None and at <= state.last):
            self._interrupt(room, "clock_fault")
            if isinstance(frame, Observation) and self._critical(frame.event, at):
                self._preserve(room, frame.raw.hex(), "clock_fault", at, True)
            self.counts["clock_fault"] += 1
            return None
        previous = self.gate.heads.get(room)
        if self.gate.expire(room, at):
            self._interrupt(room, "proof_expired")
            self.counts["proof_expired"] += 1
        wait = self.gate.pending.get(room)
        outcome = self.gate.receive(frame, at)
        kind, sample = outcome.kind, outcome.sample
        self.counts["fg3_" + kind] += 1
        if not sample:
            return None
        critical = self._critical(sample.event, at)
        if kind != "verified":
            if critical or kind in ("conflict", "storage_fault"):
                self._preserve(room, sample.raw.hex(), kind, at, critical)
            if kind == "pending":
                if wait:
                    self.counts["superseded_request"] += 1
                    if state:
                        state.break_run()
                    self.advisor.streaks.pop(key, None)
                self.coverage[room] = "awaiting_proof"
                self.outgoing[room] = outcome.request
            elif kind in ("untrusted", "storage_fault", "conflict"):
                self._interrupt(room, kind)
            return None

        self.outgoing.pop(room, None)
        cursor = sample.cursor
        gap = 0
        if previous is None:
            status = "first"
        elif previous.generation != cursor.generation:
            status = "verified_restart"
            self.advisor.streaks.pop(key, None)
        else:
            gap = cursor.seq - previous.seq - 1
            status = "gap" if gap else "next"
        self.confirmed = Input(source, at, sample.event)
        self.store.staged = sample, critical
        try:
            prepare_reference(self.store, room, at)
            result = super()._process(self.confirmed, verified_order=(status, gap),
                                      requested_at=wait.started,
                                      review_hold=bool(self.store.unresolved(room)) and not critical)
            if result is None:
                raise RuntimeError("verified FG3 input refused")
            self.coverage[room] = "verified"
            return result
        finally:
            self.store.staged = None
