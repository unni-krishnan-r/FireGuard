"""Run the existing registered FG3 receiver and local FireGuard web app."""
import argparse
from contextlib import closing, nullcontext
from getpass import getpass
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import webbrowser

import serial

from detection_engine.binding import Binding
from detection_engine.contract import Event, Kind
from detection_engine.delivery import encode
from detection_engine.fg3_receipts import CommissionedRuntime, LocalViewerRuntime
from detection_engine.gateway import ports
from detection_engine.local_view import dashboard
from detection_engine.runtime import Config, Input
from detection_engine.sources import serial_chunks
from detection_engine.stream import Framer
from section1_capture import first_generation, registration

ENGINE = Path(__file__).resolve().parents[1]
READY = re.compile(r"\[RX\] ready=1 channel_target=(?:[1-9]|1[0-3]) queued=\d+ rejected=\d+ bad=\d+ unknown=\d+ mismatch=\d+ overflow=\d+")


def open_gateway(port, **options):
    # Set both active-low control lines inactive before opening on Windows.
    link = serial.Serial(port=None, **options)
    link.dtr = link.rts = False
    link.port = port
    link.open()
    return link


def inputs(rt, origin, requested=None):
    binding = rt.cfg.binding
    source = binding.source
    start = time.monotonic()

    def now():
        return origin + time.monotonic() - start

    def ticks():
        for room in binding.rooms:
            yield Input(source, now(), silent_room=room)

    while True:
        candidates = [p["device"] for p in ports() if (p["vid"], p["pid"]) == (0x10c4, 0xea60)]
        port = requested or (candidates[0] if len(candidates) == 1 else None)
        if port in candidates:
            framer = Framer()
            rt.gateway_link = "Waiting for MainUnit"
            expires = 0
            with closing(serial_chunks(port, 115200, .25, 0, opener=open_gateway,
                                       heartbeat=True, outbound=rt.requests)) as stream:
                for chunk in stream:
                    if chunk is None:
                        break
                    if expires and now() >= expires:
                        expires = 0
                        rt.gateway_link = "Gateway heartbeat lost"
                        yield Input(source, now(), Event(Kind.DISCONNECT))
                    for line in framer.feed(chunk):
                        if not isinstance(line, str):
                            continue
                        if READY.fullmatch(line):
                            expires = now()+12
                            rt.gateway_link = "MainUnit connected"
                        elif line.startswith(("[RX] ready=", "[DHT22]", "[SYSTEM] RoomNode")):
                            if expires:
                                yield Input(source, now(), Event(Kind.DISCONNECT))
                            expires = 0
                            rt.gateway_link = ("Gateway unavailable" if line.startswith("[RX]")
                                               else "RoomNode output only")
                        elif expires and line.startswith("DATA3,"):
                            yield Input(source, now(), Event(Kind.DIAGNOSTIC, "FG3"), raw=line)
                    yield from ticks()
        rt.gateway_link = "Gateway port unavailable"
        yield Input(source, now(), Event(Kind.DISCONNECT))
        for _ in range(8):
            yield from ticks()
            time.sleep(.25)


def consume(rt, stream, expected, update, seconds=None, report=None):
    deadline = time.monotonic()+seconds if seconds else None
    last = None
    for item in stream:
        result = rt.process(item)
        if rt.gateway_link != last:
            last = rt.gateway_link
            print(last, flush=True)
            if report:
                report(last)
        if any(p.sample.cursor.generation != expected for p in rt.gate.pending.values()):
            raise ValueError("reservation mismatch")
        if (any(v in ("clock_fault", "untrusted", "storage_fault", "conflict") for v in rt.coverage.values())
                or any(rt.counts[k] for k in ("frame_rejected", "fg3_retired", "fg3_historical",
                                              "fg3_unmatched_proof", "registration_rejected"))):
            raise ValueError("authentication hold")
        if result:
            snap, _ = result
            if report and rt.confirmed:
                reading = rt.confirmed.event.reading
                report(encode(dict(verified=rt.counts["fg3_verified"], room=reading.room,
                                   seq=reading.seq, received=reading.received_utc.isoformat(),
                                   severity=snap.severity, health=snap.health,
                                   temperature_c=reading.temperature_c.value, humidity_pct=reading.humidity_pct.value,
                                   mq2_adc=reading.mq2_adc.value, flame_adc=reading.flame_adc.value)))
            print(encode(dict(room=item.silent_room or rt.confirmed.event.reading.room,
                              severity=snap.severity, health=snap.health,
                              verified=bool(rt.confirmed), incident=snap.incident_id,
                              fields={s.value: f.current.value for s, f in snap.features.items()}
                              if rt.confirmed else {})), flush=True)
        if update:
            update()
        if deadline and time.monotonic() >= deadline:
            return


def commissioned(path, local):
    """Only for a separately approved, destination-pinned registration."""
    from detection_engine.operational import Commission
    from detection_engine.quota import WriteBudget
    from prepare_fg3 import _unique
    data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    binding = Binding.parse(encode(data.pop("binding")))
    public = binding.public()
    public.pop("destination", None)
    public.pop("relay", None)
    if not binding.destination or public != local.public():
        raise ValueError("binding mismatch")
    budget = WriteBudget(data.pop("ledger"), data["project"])
    plan = Commission(binding=binding, budget=budget, **data)
    plan.validate()
    return plan


def delivery_after_hold(plan, rt, stream):
    """Acquire to SQLite while the first Pacific day is reserved in full."""
    from datetime import datetime
    from detection_engine.quota import PACIFIC
    check = 0
    for item in stream:
        if time.monotonic() >= check:
            check = time.monotonic() + 30
            local = datetime.now(PACIFIC)
            if local.hour * 60 + local.minute >= 10 and not plan.budget.usage().get("unreconciled_hold"):
                plan.start(rt)
                print("Firestore workers started after quota hold", flush=True)
                yield item
                yield from stream
                return
        yield item


def main(*, password=None, seconds=None, report=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="select an existing USB gateway if multiple ports match")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--resume-origin", type=float, help="reconciled elapsed seconds for an older checkpoint")
    parser.add_argument("--generation", type=int, help="independently confirmed next reservation on resume")
    parser.add_argument("--commission", type=Path, help="separately approved operational plan, disables local web")
    parser.add_argument("--relay", type=Path, help="Firebase engine account settings for the pinned RTDB transport")
    args = parser.parse_args()
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/C3D-ESP1"
    work = root/"working"
    if any(p.is_symlink() or p.is_junction() for p in (root.parent, root, work, root/"bundle", root/"pin")):
        raise ValueError("unsafe registration path")
    local, keys = registration(root)
    plan = commissioned(args.commission, local) if args.commission else None
    binding = plan.binding if plan else local
    relay = None
    if args.relay:
        if args.port or not plan or not binding.relay or not sys.stdin.isatty():
            parser.error("relay requires a pinned commission, no serial port and an interactive terminal")
        from detection_engine.firebase_relay import Relay, relay_inputs
        from prepare_fg3 import _unique
        settings = json.loads(args.relay.read_bytes(), object_pairs_hook=_unique)
        if set(settings) != {"api_key", "email"}:
            parser.error("expected public API key and engine email only")
        relay = Relay(binding, **settings, password=getpass("Firebase relay engine password: "))
    directory = ENGINE/"generated/section1-web"
    if not plan:
        if os.getenv("FIREGUARD_VIEWER_JSON"):
            parser.error("use an isolated local build shell")
        if args.build or not (directory/"index.html").is_file():
            subprocess.run(["node", "node_modules/vite/bin/vite.js", "build",
                            "--outDir", "detection-engine/generated/section1-web"],
                           cwd=ENGINE.parent, check=True)
        if password is None:
            if not sys.stdin.isatty():
                parser.error("interactive terminal required")
            password = getpass("Temporary local viewer passphrase (16-128 printable ASCII characters): ")
        if not (16 <= len(password) <= 128 and password.isascii() and password.isprintable()
                and password.strip() == password):
            parser.error("invalid temporary viewer passphrase")
    db = work/("commissioned-fg3.sqlite" if plan else "section1-fg3.sqlite")
    anchor = db.with_suffix(".origin")
    if db.is_symlink() or anchor.is_symlink() or (not db.exists() and any(work.glob(db.name+"*"))):
        raise ValueError("checkpoint hold")
    if not db.exists() and (anchor.exists() or args.resume_origin is not None):
        raise ValueError("missing checkpoint")
    if db.exists() and not anchor.exists() and args.resume_origin is None:
        parser.error("existing capture needs --resume-origin including elapsed downtime")
    origin = args.resume_origin
    if origin is None:
        origin = time.time()-float(anchor.read_text()) if anchor.exists() else 0.
    if not math.isfinite(origin) or origin < 0:
        raise ValueError("clock hold")
    cfg = Config(binding=binding, database=db, telemetry_every=1, continuity=True, timeout=.25, retries=0)
    runtime = CommissionedRuntime if plan else LocalViewerRuntime
    with runtime(cfg, keys) as rt:
        room, = binding.rooms
        head = rt.gate.heads.get(room)
        expected = head.generation if head else first_generation(root, local)
        if args.generation is not None:
            if not expected <= args.generation <= min(2**64-1, expected+int(bool(head))):
                raise ValueError("reservation mismatch")
            expected = args.generation
        if rt.store.unresolved(room) or any(state.clock >= origin for state in rt.monitor.rooms.values()):
            raise ValueError("checkpoint hold")
        if not anchor.exists():
            with anchor.open("x") as f:
                f.write(str(time.time()-origin))
        elif args.resume_origin is not None:
            raise ValueError("elapsed origin already recorded")
        rt.gateway_link = "Waiting for MainUnit"
        held = plan and plan.budget.usage().get("unreconciled_hold")
        if plan:
            rt.store.transport = "rtdb" if relay else "usb"
            if held:
                print("Firestore held pending Pacific quota reset. Local acquisition enabled.", flush=True)
            else:
                plan.start(rt)
        viewer = nullcontext((None, None)) if plan else dashboard(rt, directory, password)
        stream = relay_inputs(rt, origin, relay) if relay else inputs(rt, origin, args.port)
        with viewer as (port, update), closing(stream):
            if port:
                url = f"http://127.0.0.1:{port}/?mode=local"
                print(url, flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
            consume(rt, delivery_after_hold(plan, rt, stream) if held else stream, expected, update, seconds, report)
            print("Verified observations:", rt.counts["fg3_verified"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Monitoring stopped. Checkpoint retained.")
    except Exception as exc:
        sys.exit(f"Monitoring stopped ({type(exc).__name__}). Preserve the registration and checkpoint.")
