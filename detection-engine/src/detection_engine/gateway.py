"""Explicit Gateway selection, mock acquisition and local recorded replay."""
import argparse
from contextlib import closing, nullcontext
from dataclasses import asdict, replace
import logging
from math import ceil, isfinite
from pathlib import Path
import re
import shutil
from time import monotonic, sleep

import serial
from serial.tools import list_ports

from .advisory import FORMAT as MODEL_FORMAT, REVIEW_POLICIES
from .binding import Binding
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
        p.add_argument("--binding", type=Path, help="explicit v2 Gateway and RoomNode registration JSON")
        p.add_argument("--restart-keys", type=Path, help="private FG3 enrollment for local capture")
        p.add_argument("--review-roster", type=Path, help="pinned FG3 public reviewer keys")
        p.add_argument("--review-only", action="store_true", help="existing local checkpoint, no port access")
        p.add_argument("--review-request", type=Path, help="signed request for --review-only")
        p.add_argument("--review-after", default="", help="page after this evidence id")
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
        p.add_argument("--telemetry-every", type=int, help="queue every Nth sequence (default off)")
        p.add_argument("--protect-telemetry", action="store_true",
                       help="when sampling, retain all transitions, incidents and degraded readings")
        p.add_argument("--continuity", action="store_true",
                       help="use v2 checkpoint (explicit migration required for an existing v1 DB)")
        p.add_argument("--outbox-limit", type=int, help="admitted rows including dead events (default 10000)")
        if cmd != "session-replay":
            p.add_argument("--demo-preset", action="store_true",
                           help="75000 rows, every reading, plan for up to three hours")
    a = p.parse_args(argv)
    if getattr(a, "demo_preset", False):
        if a.outbox_limit is not None or a.telemetry_every is not None:
            p.error("--demo-preset cannot be combined with explicit queue settings")
        if getattr(a, "duration", None) is not None and not 0 < a.duration <= 10800:
            p.error("demo duration must be in (0, 10800] seconds")
        if cmd == "live" and a.duration is None:
            a.duration = 10800
        a.outbox_limit, a.telemetry_every = 75000, 1
    if hasattr(a, "outbox_limit"):
        if not a.db and (a.outbox_limit is not None or a.continuity):
            p.error("outbox settings require --db")
        if a.outbox_limit is None:
            a.outbox_limit = Config.outbox_limit
        if a.telemetry_every is None:
            a.telemetry_every = Config.telemetry_every
        if not 4 <= a.outbox_limit <= 1000000 or not 0 <= a.telemetry_every <= 1000000:
            p.error("outbox limit must be 4..1000000 and telemetry interval 0..1000000")
    return a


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
                  protect_telemetry=getattr(a, "protect_telemetry", False),
                  outbox_limit=a.outbox_limit, continuity=a.continuity,
                  settings=Settings(polarity=Polarity(a.optical or default)))


def disk_headroom(db, recording, rows, samples):
    """Planning margin in bytes per volume, including WAL and optional recording."""
    volumes = {}
    for path, budget in ((db, rows * 4096), (recording, samples * 8192)):
        if path is None:
            continue
        parent = path.resolve().parent
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        dev = parent.stat().st_dev
        if dev not in volumes:
            volumes[dev] = shutil.disk_usage(parent).free - 16 * 1024**2
        volumes[dev] -= budget
    return min(volumes.values())


class Capacity:
    """Read-only estimates for one capture. No delivery runs during acquisition."""
    def __init__(self, rt, rooms, origin, duration, preset, recording):
        self.cfg = rt.cfg
        self.origin = self.last = origin
        self.seconds = duration or (10800 if preset else None)
        self.recording = recording
        self.initial = rt.store.counts()
        self.used = sum(self.initial.values())
        self.previous = self.rate = self.level = 0
        self.room_count = rooms
        self.preset = preset
        if preset and rooms > 3:
            raise SystemExit("Demo preset supports at most three expected rooms.")
        self.update(rt, origin, startup=True)

    def update(self, rt, at, startup=False):
        generated = rt.counts["envelopes"]
        counts = rt.store.counts() if self.cfg.continuity else self.initial
        used = counts["pending"] + counts["dead"] if self.cfg.continuity else self.used + generated
        limit = self.cfg.outbox_limit
        free = limit - used
        level = 3 if free < 4 else 2 if free < 8 or used >= .95*limit else 1 if used >= .8*limit else 0
        elapsed = at - self.last
        rooms = max(self.room_count, len(rt.monitor.rooms))
        changed = (bool(counts.get("deferred")), counts["dead"], getattr(rt.store, "sync_error", False),
                   rt.delivery.paused if rt.delivery else None)
        if (not startup and elapsed < 10 and level == self.level and rooms == self.room_count
                and changed == self.changed):
            return
        self.changed = changed
        self.room_count = rooms
        if elapsed >= 10:
            self.rate = (generated - self.previous) / elapsed
            self.last, self.previous = at, generated
        nominal = rooms / (2 * self.cfg.telemetry_every) if self.cfg.telemetry_every else 0
        self.planning_rate = max(nominal, self.rate)
        remaining = max(0, self.seconds - (at-self.origin)) if self.seconds else None
        slots = rooms * ceil(remaining / 2) if remaining is not None else 0
        planned = slots * (4 if self.cfg.telemetry_every else 3)
        estimate = max(0, free) / self.planning_rate if self.planning_rate else None
        try:
            disk = disk_headroom(self.cfg.database, self.recording, planned, slots)
            available = shutil.disk_usage(self.cfg.database.parent).free
        except OSError:
            if startup:
                raise SystemExit("Cannot verify free disk space before acquisition.") from None
            disk = available = None
        warnings = []
        if self.preset and rooms > 3:
            warnings.append("demo_room_count_exceeded")
        if level:
            warnings.append({1: "outbox_80_percent", 2: "outbox_95_percent_or_under_eight_free",
                             3: "insufficient_room_for_four_events"}[level])
        if free < planned:
            warnings.append("insufficient_planned_capacity")
        if estimate is not None and remaining and estimate < remaining:
            warnings.append("estimated_shortfall")
        if disk is None or disk < 0:
            warnings.append("disk_margin_unavailable")
        if counts["dead"]:
            warnings.append("dead_rows_require_review")
        if counts.get("deferred"):
            warnings.append("synchronization_deferred")
        if changed[2] or changed[3]:
            warnings.append("synchronization_paused")
        old = getattr(self, "status", {}).get("warnings", [])
        self.status = dict(limit=limit, pending=self.initial["pending"]+generated,
                           dead=self.initial["dead"], remaining_rows=max(0, free),
                           planned_rows=planned, disk_margin_bytes=disk,
                           available_disk_bytes=available,
                           estimated_storage_bytes=planned*4096 + (slots*8192 if self.recording else 0),
                           observed_events_per_s=self.rate, estimated_offline_s=estimate,
                           estimate_only=True, warnings=warnings)
        if self.cfg.continuity:
            self.status.update(rt.store.status())
            self.status["sync_degraded"] |= bool(changed[3])
        self.level = level
        if startup or warnings != old:
            LOG.log(logging.WARNING if warnings else logging.INFO,
                    encode(dict(self.status, event="capacity_preflight" if startup else "capacity")))
        if startup and ((not self.cfg.continuity and free < max(4, planned)) or disk < 0):
            raise SystemExit("Insufficient outbox or disk headroom. Review capacity_preflight, "
                             "preserve the checkpoint and reconcile backlog before capture.")


class Console:
    def __init__(self, seconds, source, recording):
        self.seconds, self.next = seconds, 0
        self.source, self.recording = source, recording
        self.latest = {}
        self.gaps = 0
        self.capacity = None

    def observe(self, runtime, item, result):
        if self.capacity:
            self.capacity.update(runtime, item.at)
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
        report = dict(runtime.health(), notice=source_notice(self.source),
                      recording=self.recording, gap_events=self.gaps)
        if self.capacity:
            free = max(0, runtime.cfg.outbox_limit - report["pending"] - report["dead"])
            rate = self.capacity.planning_rate
            report["capacity"] = dict(self.capacity.status, pending=report["pending"], dead=report["dead"],
                                      remaining_rows=free, estimated_offline_s=free/rate if rate else None)
            if runtime.cfg.continuity:
                report["capacity"].update(runtime.store.status(), sync_paused=report["sync_paused"])
                report["capacity"]["sync_degraded"] = report["sync_degraded"]
        return report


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
        if a.binding:
            binding = Binding.parse(a.binding.read_text(encoding="utf8"))
            if (binding.gateway != a.source or set(binding.rooms) != set(rooms)
                    or binding.environment != ("operational" if physical else "synthetic")
                    or not physical and binding.gateway != "demo"):
                raise ValueError("Gateway arguments disagree with registration")
            cfg = replace(cfg, binding=binding)
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", a.source) or len(set(rooms)) != len(rooms)
                or len(rooms) > cfg.settings.capacity
                or any(not ROOM.fullmatch(r) or len(r) > 15 for r in rooms)
                or not .05 <= a.retry_delay <= 60
                or (a.duration is not None and not 0 < a.duration < float("inf"))
                or (a.origin is not None and not 0 <= a.origin < float("inf"))):
            raise ValueError("invalid live arguments")
        if (a.review_only or a.review_roster or a.review_request or a.review_after) and not a.restart_keys:
            raise ValueError("FG3 enrollment required for review")
        if (a.review_request or a.review_after) and not a.review_only:
            raise ValueError("use --review-only for disposition")
        if a.review_only and (not a.db.is_file() or a.port != "OFFLINE"):
            raise ValueError("review requires existing checkpoint and --port OFFLINE")
        if physical and not a.review_only and a.port not in {p["device"] for p in ports()}:
            raise SystemExit("Selected port unavailable. Check the Gateway identity and run ports again.")
        if physical and not a.restart_keys:
            raise SystemExit("Live capture requires FG3 enrollment, --binding and --continuity.")
    if a.record and (a.record.exists() or a.record.resolve() in a.db.resolve().parents
                     or a.record.resolve() == a.db.resolve()):
        raise ValueError("recording directory must be new and separate from database")
    if not physical and a.db.exists() and not (live and cfg.continuity and a.origin is not None):
        raise ValueError("mock capture needs a fresh database")
    source = Source("gateway:"+a.source if physical else "mock-serial:demo", not physical)
    origin = (a.origin or 0.) if live else 0.
    notes = metadata(a.metadata)
    if live and a.restart_keys:
        if not cfg.binding or a.record or a.timeout > 1:
            raise ValueError("FG3 requires a binding, timeout <= 1 s and no legacy recorder")
        from .proof import load_keys
        from .restart import RestartRuntime
        from .review import document
        runtime = RestartRuntime(cfg, load_keys(a.restart_keys, cfg.binding),
                                 reviewers=document(a.review_roster) if a.review_roster else None)
        if a.review_only:
            with runtime as rt:
                receipt = rt.review(document(a.review_request)) if a.review_request else None
                return dict(receipt=receipt, enabled=bool(rt.store.reviewers),
                            rooms={r: dict(unresolved=rt.store.unresolved(r),
                                           cards=rt.review_cards(r, a.review_after)) for r in rooms})
    else:
        runtime = Runtime(cfg)
    with runtime as rt:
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
                      outbox_limit=cfg.outbox_limit, demo_preset=a.demo_preset,
                      continuity=cfg.continuity,
                      model_format=MODEL_FORMAT if model else None, model_sha256=model.pin if model else None,
                      origin_s=origin, resumed=bool(restored))
        context = Recorder(a.record, source, "physical_serial" if physical else "mock_serial",
                           config, notes, cfg.settings.capacity) if a.record else nullcontext()
        console = Console(a.monitor_seconds, source, "open" if a.record else "off")
        console.capacity = Capacity(rt, len(rooms), origin, getattr(a, "duration", None),
                                    a.demo_preset, a.record)

        connected = False

        def link(state):
            nonlocal connected
            connected = state == "connected"
            LOG.info(encode(dict(event="serial", state=state, notice=source_notice(source))))

        stream = serial_inputs(cfg, a.port if live else "MOCK", source, rooms,
                               opener=serial.Serial if physical else mock,
                               clock=monotonic if physical else mock.clock, origin=origin,
                               delay=config["retry_delay"], status=link,
                               outbound=getattr(rt, "requests", None))
        with context as recorder:
            with closing(stream):
                for item in stream:
                    if recorder:
                        recorder.receive(item)
                    try:
                        result = rt.process(item)
                    except OverflowError:
                        if rt.failure == "outbox_capacity":
                            LOG.error("Outbox full. Capture stopped. Current reading and transition "
                                      "were not committed. Preserve input for explicit replay.")
                        raise
                    if recorder:
                        recorder.processed(result)
                    console.observe(rt, getattr(rt, "confirmed", None) or item, result)
                    if (live and connected and a.duration and item.at-origin >= a.duration
                            and item.silent_room == rooms[-1]):
                        break
                else:
                    if live:
                        raise SystemExit("Serial attempts exhausted. Check port access, permissions and "
                                         "other owners. Any recording is incomplete.")
            if not physical and not cfg.continuity:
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
