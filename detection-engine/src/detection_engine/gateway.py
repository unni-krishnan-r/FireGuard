"""Explicit Gateway selection, mock acquisition and local recorded replay."""
import argparse
from contextlib import closing, nullcontext
from dataclasses import asdict
import logging
from math import isfinite
from pathlib import Path
import re
from time import monotonic, sleep

import serial
from serial.tools import list_ports

from .advisory import FORMAT as MODEL_FORMAT, REVIEW_POLICIES
from .contract import Quality, ROOM, Source
from .delivery import EXPERIMENT, MockBackend, encode, source_notice
from .recording import (Recorder, checked_session, decision, metadata, records,
                        replay_input, utc)
from .runtime import Config, Runtime, serial_inputs
from .settings import Polarity, Settings

LOG = logging.getLogger("fireguard")
COMMANDS = ("ports", "live", "record-demo", "session-check", "session-replay")
RELEASE = "day02-rc1"


def arguments(argv):
    cmd = argv[0]
    p = argparse.ArgumentParser(description=EXPERIMENT)
    p.add_argument("command", choices=COMMANDS)
    if cmd in ("session-check", "session-replay"):
        p.add_argument("--session", type=Path, required=True)
    if cmd in ("live", "record-demo"):
        p.add_argument("--record", type=Path, required=cmd == "record-demo")
        p.add_argument("--metadata", type=Path)
    if cmd == "live":
        p.add_argument("--port", required=True, help="explicitly identified Gateway only")
        p.add_argument("--room", action="append", required=True)
        p.add_argument("--source", default="local")
        p.add_argument("--baud", type=int, default=115200)
        p.add_argument("--timeout", type=float, default=1)
        p.add_argument("--retries", type=int, default=3)
        p.add_argument("--retry-delay", type=float, default=.5)
        p.add_argument("--duration", type=float, help="elapsed seconds, otherwise until interrupted")
        p.add_argument("--origin", type=float, help="continuing elapsed seconds for resume")
    if cmd == "session-replay":
        p.add_argument("--speed", type=float, default=0, help="0 = accelerated, 1 = recorded pace")
    if cmd in ("live", "record-demo", "session-replay"):
        p.add_argument("--db", type=Path, required=cmd != "session-replay")
        p.add_argument("--mode", choices=("rule", "hybrid"), default="rule")
        p.add_argument("--review-policy", choices=REVIEW_POLICIES, default="original")
        p.add_argument("--model", type=Path)
        p.add_argument("--sha256", default="")
        p.add_argument("--optical", choices=tuple(Polarity))
        p.add_argument("--monitor-seconds", type=float, default=5)
        p.add_argument("--telemetry-every", type=int, default=0)
    return p.parse_args(argv)


def ports():
    # Deliberately omit serial numbers, hardware paths and free-form descriptors.
    return [dict(device=p.device, vid=p.vid, pid=p.pid) for p in list_ports.comports()]


def configuration(a, default):
    if not 0 <= a.monitor_seconds <= 86400:
        raise ValueError("invalid monitoring interval")
    return Config(mode=a.mode, review_policy=a.review_policy, database=a.db,
                  model=a.model, trusted_sha256=a.sha256,
                  baud=getattr(a, "baud", 115200), timeout=getattr(a, "timeout", 1),
                  retries=getattr(a, "retries", 1), telemetry_every=a.telemetry_every,
                  settings=Settings(polarity=Polarity(a.optical or default)))


class Console:
    def __init__(self, seconds, source, recording):
        self.seconds, self.next = seconds, 0
        self.source, self.recording = source, recording
        self.latest = {}
        self.gaps = 0

    def observe(self, runtime, item, result):
        if result:
            snap, _ = result
            room = item.event.reading.room if item.event else item.silent_room
            view = self.latest.setdefault(room, {})
            if snap.features:
                view["sample_s"] = item.at
                view["fields"] = {s.value: asdict(x.current) for s, x in snap.features.items()}
                last = view.setdefault("last_valid", {})
                for sensor, x in snap.features.items():
                    if x.current.quality == Quality.VALID:
                        last[sensor.value] = dict(at_s=item.at, value=x.current.value)
            view.update(health=snap.health, severity=snap.severity, active=bool(snap.incident_id))
            self.gaps += int(bool({"GAP", "ROLLOVER_GAP"} & set(snap.reasons)))
        if self.seconds and item.at >= self.next:
            self.next = item.at+self.seconds
            LOG.info(encode(dict(self.report(runtime), event="monitor", at_s=item.at,
                                 latest=self.latest)))

    def report(self, runtime):
        return dict(runtime.health(), notice=source_notice(self.source),
                    recording=self.recording, gap_events=self.gaps)


class MockSerial:
    """Two finite read scripts. No device access, including on reconnect."""
    def __init__(self):
        self.at = 0.
        self.scripts = iter((
            [(0, b"gateway ready\nDATA,B1-F1-"),
             (1, b"R101,1,25.0,50.0,310,1800\r\nDATA,B1-F1-R102,1,nan,nan,-1,0\n"),
             (2, b"DATA,broken\nDATA,B1-F1-R101,1,25.0,50.0,310,1800\n"),
             (4, b"DATA,B1-F1-R101,4,64.0,52.0,2350,1800\n"),
             (5, b"DATA,B1-F1-R102,2,21.0,90.0,4500,1800\nDATA,partial")],
            [(22, b"gateway restarted\n"),
             (24, b"DATA,B1-F1-R101,5,nan,nan,-1,-1\n"),
             (26, b"DATA,B1-F1-R102,3,26.0,54.0,320,1830\n")] +
            [(28+2*i, f"DATA,B1-F1-R101,{6+i},25.0,54.0,310,1800\n".encode())
             for i in range(5)]))

    def clock(self):
        self.at += .0001
        return self.at

    def __call__(self, **kwargs):
        self.script = iter(next(self.scripts))
        self.is_open = True
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.is_open = False

    def read(self, size):
        try:
            self.at, chunk = next(self.script)
        except StopIteration:
            raise OSError("scripted disconnect") from None
        return chunk


def capture(a, *, mock=None):
    # An injected device always gets mock provenance, even for a live-path test.
    live = a.command == "live"
    physical = mock is None
    if physical and not live:
        raise ValueError("explicit live command required")
    cfg = configuration(a, "unknown" if live else "falling")
    rooms = tuple(a.room) if live else ("B1-F1-R101", "B1-F1-R102")
    if live:
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", a.source) or len(set(rooms)) != len(rooms)
                or len(rooms) > cfg.settings.capacity
                or any(not ROOM.fullmatch(r) or len(r) > 15 for r in rooms)
                or not .05 <= a.retry_delay <= 60
                or (a.duration is not None and not 0 < a.duration < float("inf"))
                or (a.origin is not None and not 0 <= a.origin < float("inf"))):
            raise ValueError("invalid live arguments")
        if physical and a.port not in {p["device"] for p in ports()}:
            raise SystemExit("Selected port unavailable. Check the Gateway identity and run ports again.")
    if a.record and (a.record.exists() or a.record.resolve() in a.db.resolve().parents
                     or a.record.resolve() == a.db.resolve()):
        raise ValueError("recording directory must be new and separate from database")
    if not physical and a.db.exists():
        raise ValueError("mock capture needs a fresh database")
    source = Source("gateway:"+a.source if physical else "mock-serial:demo", not physical)
    origin = (a.origin or 0.) if live else 0.
    notes = metadata(a.metadata)
    with Runtime(cfg) as rt:
        restored = [state for (src, _), state in rt.monitor.rooms.items() if src == source]
        if rt.monitor.rooms and (len(restored) != len(rt.monitor.rooms) or
                                 origin <= max(s.clock for s in restored)):
            raise SystemExit("Checkpoint requires the same source and a continuing --origin.")
        rooms = tuple(dict.fromkeys((*rooms, *(s.room for s in restored))))
        if len(rooms) > cfg.settings.capacity:
            raise ValueError("expected rooms exceed capacity")
        model = rt.advisor.model
        config = dict(release=RELEASE, settings=asdict(cfg.settings), mode=cfg.mode,
                      effective=rt.health()["effective"], review_policy=cfg.review_policy,
                      expected_rooms=rooms, baud=cfg.baud, timeout=cfg.timeout, retries=cfg.retries,
                      retry_delay=a.retry_delay if live else 0, telemetry_every=cfg.telemetry_every,
                      model_format=MODEL_FORMAT if model else None, model_sha256=model.pin if model else None,
                      origin_s=origin, resumed=bool(restored))
        context = Recorder(a.record, source, "physical_serial" if physical else "mock_serial",
                           config, notes, cfg.settings.capacity) if a.record else nullcontext()
        console = Console(a.monitor_seconds, source, "open" if a.record else "off")

        connected = False

        def link(state):
            nonlocal connected
            connected = state == "connected"
            LOG.info(encode(dict(event="serial", state=state, notice=source_notice(source))))

        stream = serial_inputs(cfg, a.port if live else "MOCK", source, rooms,
                               opener=serial.Serial if physical else mock,
                               clock=monotonic if physical else mock.clock, origin=origin,
                               delay=config["retry_delay"], status=link)
        with context as recorder:
            with closing(stream):
                for item in stream:
                    if recorder:
                        recorder.receive(item)
                    result = rt.process(item)
                    if recorder:
                        recorder.processed(result)
                    console.observe(rt, item, result)
                    if (live and connected and a.duration and item.at-origin >= a.duration
                            and item.silent_room == rooms[-1]):
                        break
                else:
                    if live:
                        raise SystemExit("Serial attempts exhausted. Check port access, permissions and "
                                         "other owners. Any recording is incomplete.")
            if not physical:
                receiver = MockBackend(failures=1)
                rt.store.deliver(receiver, now=0)
                rt.store.deliver(receiver, now=1)
            report = console.report(rt)
            if recorder:
                report.update(recording="sealed", session_id=recorder.session)
                recorder.finish(report)
            return report


def replay(a, info, summary, source):
    if (not isfinite(a.speed) or a.speed < 0 or (a.db and a.db.exists())):
        raise ValueError("invalid replay speed or database already exists")
    cfg = configuration(a, info["software"]["settings"]["polarity"])
    console = Console(a.monitor_seconds, source, "off")
    matched = 0
    with Runtime(cfg) as rt:
        previous = None
        started = utc()
        for row, expected in zip(records(a.session/"observations.jsonl"),
                                 records(a.session/"decisions.jsonl"), strict=True):
            item = replay_input(source, row)
            if a.speed and previous is not None:
                sleep((item.at-previous)/a.speed)
            previous = item.at
            result = rt.process(item)
            matched += int(decision(row["index"], result) == expected)
            console.observe(rt, item, result)
        return dict(console.report(rt), original_source=info["source_type"],
                    original_session=info["session_id"], replay_started_utc=started,
                    rows=summary["rows"], identical_decisions=matched,
                    equivalent=matched == summary["rows"])


def run(a):
    if a.command == "ports":
        return dict(ports=ports(), notice="Unverified devices. No port opened.")
    if a.command == "record-demo":
        return capture(a, mock=MockSerial())
    if a.command == "live":
        return capture(a)
    info, summary, source = checked_session(a.session)
    if a.command == "session-check":
        return dict(verified=True, session_id=info["session_id"], notice=source_notice(source),
                    original_source=info["source_type"], rows=summary["rows"],
                    counts=summary["counts"], rooms=summary["rooms"])
    return replay(a, info, summary, source)
