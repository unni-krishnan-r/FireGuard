"""Local append-only acquisition sessions. Only a sealed session is replayable."""
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
from datetime import UTC, datetime
import json
import logging
import os
import uuid

from .continuity import Tracker
from .contract import Event, Kind, ROOM, Source
from .corpus import digest, save
from .delivery import encode, source_notice
from .runtime import Input
from .stream import decode

FORMAT = "fireguard-session-1"
FILES = ("session.json", "observations.jsonl", "decisions.jsonl", "summary.json")
CONTEXT = ("hardware", "firmware", "sensor_modules", "calibration", "environment", "room_notes")
TYPES = {"mock_serial": True, "physical_serial": False}


def utc():
    return datetime.now(UTC).isoformat()


def metadata(path):
    data = read_object(path) if path else {}
    if set(data) - set(CONTEXT) or any(
            v is not None and (not isinstance(v, str) or len(v) > 512) for v in data.values()):
        raise ValueError("invalid collection notes")
    return {key: data.get(key) for key in CONTEXT}


def read_object(path):
    if path.stat().st_size > 1_000_000:
        raise ValueError("oversized session metadata")
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict):
        raise ValueError("expected metadata object")
    return data


def records(path):
    with path.open("rb") as f:
        while line := f.readline(16385):
            if len(line) > 16384 or not line.endswith(b"\n"):
                raise ValueError("truncated or oversized session row")
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("expected session object")
            yield row


def decision(index, result):
    if not result:
        return dict(index=index, snapshot=None)
    snap, advice = result
    return dict(index=index, snapshot=dict(
        severity=snap.severity, health=snap.health, active=snap.incident_id is not None,
        baseline_ready=snap.baseline_ready, reasons=list(snap.reasons),
        action=snap.transition.action if snap.transition else None, advice=asdict(advice)))


class Quality:
    """Session-local wire counts before runtime deduplication."""
    def __init__(self, capacity):
        self.tracker = Tracker(capacity=capacity)
        self.rooms = {}
        self.counts = Counter()

    def observe(self, item):
        event = item.event
        kind = event.kind if event else "tick"
        self.counts[kind] += 1
        r = event.reading if event else None
        row = dict(at_s=item.at, kind=kind, reason=event.reason if event else "",
                   room=r.room if r else item.silent_room, raw=item.raw,
                   seq=None, fields=None, continuity=None, gap=0)
        if r:
            if r.room not in self.rooms and len(self.rooms) >= self.tracker.capacity:
                raise OverflowError("recording room limit")
            counts = self.rooms.setdefault(r.room, Counter())
            counts[kind] += 1
            fields = {k: asdict(getattr(r, k)) for k in
                      ("temperature_c", "humidity_pct", "mq2_adc", "flame_adc")}
            for k, measurement in fields.items():
                counts[k+"_"+measurement["quality"]] += 1
            row.update(seq=r.seq, fields=fields)
            if kind == Kind.ACCEPTED:
                state, gap = self.tracker.observe(item.source, r.room, r.seq)
                row.update(continuity=state, gap=gap)
                counts[state] += 1
                counts["provisional_skipped"] += gap
        return row


class Recorder:
    def __init__(self, folder, source, origin, config, notes, capacity):
        self.folder = folder
        self.quality = Quality(capacity)
        self.session = uuid.uuid4().hex
        self.info = dict(format=FORMAT, session_id=self.session, started_utc=utc(),
                         source_type=origin, synthetic=source.synthetic, notice=source_notice(source),
                         context=notes, software=config, device_id=None, gateway_id=None,
                         boot_id=None, acquired_utc=None, uptime_ms=None,
                         limitations=["host ingestion times only", "no authenticated device identity",
                                      "diagnostic and malformed text omitted", "no independent labels"])
        if TYPES[origin] is not source.synthetic:
            raise ValueError("provenance mismatch")
        self.index = 0
        self.stack = ExitStack()

    def __enter__(self):
        self.folder.mkdir(parents=True, exist_ok=False)
        save(self.folder/"session.json", self.info)
        try:
            self.inputs, self.outputs = [
                self.stack.enter_context((self.folder/name).open("x", encoding="utf8", newline="\n"))
                for name in FILES[1:3]]
        except BaseException:
            self.stack.close()
            raise
        return self

    def receive(self, item):
        row = self.quality.observe(item)
        reading = item.event.reading if item.event else None
        self.index += 1
        row.update(index=self.index, session_id=self.session,
                   received_utc=reading.received_utc.isoformat() if reading else utc())
        self.inputs.write(encode(row)+"\n")
        self.inputs.flush()

    def processed(self, result):
        self.outputs.write(encode(decision(self.index, result))+"\n")
        self.outputs.flush()

    def finish(self, report):
        # Publish the completion marker only after both files closed successfully.
        for stream in (self.inputs, self.outputs):
            stream.flush()
            os.fsync(stream.fileno())
        self.stack.close()
        save(self.folder/"summary.json", dict(session_id=self.session, ended_utc=utc(),
             rows=self.index, counts=self.quality.counts, rooms=self.quality.rooms, runtime=report))
        manifest = dict(format=FORMAT, complete=True, session_id=self.session,
                        hashes={k: digest(self.folder/k) for k in FILES})
        save(self.folder/"manifest.tmp", manifest)
        (self.folder/"manifest.tmp").rename(self.folder/"manifest.json")

    def __exit__(self, *args):
        self.stack.close()
        if not (self.folder/"manifest.json").exists():
            logging.getLogger("fireguard").error(encode({"event": "recording_incomplete"}))
            # This marker is best effort. A missing seal always means incomplete.
            try:
                save(self.folder/"incomplete.json", dict(complete=False, stopped_utc=utc(),
                     rows_attempted=self.index, session_id=self.session))
            except OSError:
                logging.getLogger("fireguard").error(encode({"event": "incomplete_marker_failed"}))


def replay_input(source, row):
    at = row["at_s"]
    if type(at) not in (int, float) or not 0 <= at < float("inf"):
        raise ValueError("invalid elapsed time")
    if row["kind"] == "tick":
        if not ROOM.fullmatch(row["room"]) or len(row["room"]) > 15:
            raise ValueError("invalid tick")
        return Input(source, at, silent_room=row["room"])
    raw = row["raw"]
    if raw is not None:
        if len(raw) > 256 or "\n" in raw or "\r" in raw:
            raise ValueError("invalid stored DATA line")
        event, = decode(source, [(raw+"\n").encode("ascii")])
        if not event.reading:
            raise ValueError("invalid stored measurement")
    else:
        kind = Kind(row["kind"])
        if kind == Kind.ACCEPTED:
            raise ValueError("missing DATA line")
        event = Event(kind, row["reason"])
    return Input(source, at, event, raw=raw)


def checked_session(folder):
    if not (folder/"manifest.json").is_file():
        raise ValueError("unsealed session")
    manifest = read_object(folder/"manifest.json")
    if (manifest["format"] != FORMAT or manifest["complete"] is not True
            or set(manifest["hashes"]) != set(FILES)
            or any(digest(folder/k) != manifest["hashes"][k] for k in FILES)):
        raise ValueError("session integrity failure")
    info = read_object(folder/"session.json")
    session = info["session_id"]
    summary = read_object(folder/"summary.json")
    if (uuid.UUID(hex=session).hex != session or session != manifest["session_id"]
            or session != summary["session_id"] or info["format"] != FORMAT
            or TYPES[info["source_type"]] is not info["synthetic"]):
        raise ValueError("inconsistent identity")
    source = Source("session-replay:"+session, info["synthetic"])
    quality = Quality(128)
    last = count = 0
    for count, (row, prediction) in enumerate(zip(records(folder/FILES[1]),
                                                   records(folder/FILES[2]), strict=True), 1):
        if (row.pop("session_id") != session or row.pop("index") != count
                or prediction["index"] != count or row["at_s"] < last
                or datetime.fromisoformat(row.pop("received_utc")).tzinfo is None
                or encode(quality.observe(replay_input(source, row))) != encode(row)):
            raise ValueError("session normalization mismatch")
        last = row["at_s"]
    if (count != summary["rows"] or quality.counts != summary["counts"]
            or quality.rooms != summary["rooms"]):
        raise ValueError("quality mismatch")
    return info, summary, source
