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
from detection_engine.contract import Event, Kind, Quality
from detection_engine.delivery import encode
from detection_engine.fg3_receipts import CommissionedRuntime, LocalViewerRuntime
from detection_engine.gateway import ports
from detection_engine.local_view import dashboard
from detection_engine.runtime import Config, Input
from detection_engine.sources import serial_chunks
from detection_engine.stream import Framer
import generation_recovery as recovery
from section1_reservation import InspectionHold
from section1_capture import registration

ENGINE = Path(__file__).resolve().parents[1]
READY = re.compile(r"\[RX\] ready=1 channel_target=(?:[1-9]|1[0-3]) queued=\d+ rejected=\d+ bad=\d+ unknown=\d+ mismatch=\d+ overflow=\d+")


def mounted_port(board="ESP1"):
    """The operator verifies electrical isolation. USB inventory cannot measure it."""
    if board not in ("ESP1","ESP-M") or not sys.stdin.isatty():
        raise ValueError("isolation hold")
    candidates = [p["device"] for p in ports() if (p["vid"], p["pid"]) == (0x10c4, 0xea60)]
    if len(candidates) != 1:
        raise ValueError("isolation hold")
    port, = candidates
    print(f"Only adapter: {port}. Confirm mounted {board} in manual ROM, USB power only, "
          "all external rails, grounds and signal paths isolated, other board disconnected.")
    if input(f"Type ISOLATED {board} or Ctrl+C to stop: ") != f"ISOLATED {board}":
        raise ValueError("isolation hold")
    return port  # manual_rom checks again immediately before opening.


def wait_for_gateway(approval_until):
    """Allow Windows USB enumeration to finish after the supervised cable move."""
    deadline = min(approval_until, time.monotonic()+15)
    while True:
        adapters = [p["device"] for p in ports() if (p["vid"], p["pid"]) == (0x10c4, 0xea60)]
        now = time.monotonic()
        if now >= approval_until:
            raise ValueError("recovery approval expired")
        if len(adapters) == 1:
            return adapters[0]
        if adapters or now >= deadline:
            raise ValueError("gateway hold")
        time.sleep(min(.25, deadline-now))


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


class PendingReservationHold(ValueError):
    """Allow only decoded numeric diagnostics, never a proof or boot identifier."""
    def __init__(self, expected, pending, peer_collision):
        super().__init__("reservation mismatch")
        cursor = pending.sample.cursor
        reason = "peer boot collision" if peer_collision else "unexpected generation"
        self.diagnostic = (
            f"Reservation hold ({reason}). Expected generation {expected}. "
            f"Unconfirmed frame generation={cursor.generation} sequence={cursor.seq} "
            f"uptime_ms={pending.sample.event.reading.uptime_ms}. "
            "No proof completed for this frame. Run --check-state. "
            "Reconcile independently before any restart."
        )


def consume(rt, stream, expected, update, seconds=None, report=None, *, peer=None, approval_until=None):
    deadline = time.monotonic()+seconds if seconds else None
    last = None
    consecutive = 0
    proved = 0
    previous = None
    for item in stream:
        if approval_until is not None and time.monotonic() >= approval_until:
            raise ValueError("recovery approval expired")
        waits = rt.gate.pending.copy()
        result = rt.process(item)
        if rt.gateway_link != last:
            last = rt.gateway_link
            print(last, flush=True)
            if report:
                report(last)
        for room, pending in tuple(rt.gate.pending.items()):
            cursor = pending.sample.cursor
            peer_collision = peer is not None and cursor.boot == peer.boot
            if cursor.generation != expected or peer_collision:
                rt._interrupt(room, "unverified")
                raise PendingReservationHold(expected, pending, peer_collision)
        if (any(v in ("clock_fault", "untrusted", "storage_fault", "conflict") for v in rt.coverage.values())
                or any(rt.counts[k] for k in ("frame_rejected", "fg3_retired", "fg3_historical",
                                              "fg3_unmatched_proof", "registration_rejected"))):
            raise ValueError("authentication hold")
        if (item.event and item.event.kind == Kind.DISCONNECT or
                any(v not in ("verified", "awaiting_proof") for v in rt.coverage.values())):
            consecutive = proved = 0
        if result:
            snap, _ = result
            details = {}
            if rt.confirmed:
                approval_until = None
                reading = rt.confirmed.event.reading
                head = rt.gate.heads[reading.room]
                proof_ms = round((item.at-waits[reading.room].started)*1000, 3)
                complete = (reading.uptime_ms >= 600000 and not rt.store.unresolved(reading.room)
                            and all(m.quality == Quality.VALID for m in reading.measurements))
                if proved and (head.seq != previous+1 or "COMMUNICATION_RESTORED" in snap.reasons):
                    consecutive = proved = 0
                # A committed partial observation proves communication independently of calibration.
                proved += 1
                consecutive = consecutive+1 if complete else 0
                previous = head.seq
                details = dict(generation=head.generation, sequence=head.seq, uptime_ms=reading.uptime_ms,
                               proof_ms=proof_ms, consecutive_full_samples=consecutive,
                               consecutive_verified_samples=proved,
                               channel_quality={s.value: f.current.quality.value for s, f in snap.features.items()},
                               faults=rt.health()["freshness"][reading.room]["sensor_faults"])
            if report and rt.confirmed:
                report(encode(dict(verified=rt.counts["fg3_verified"], room=reading.room,
                                   seq=reading.seq, received=reading.received_utc.isoformat(),
                                   severity=snap.severity, health=snap.health,
                                   temperature_c=reading.temperature_c.value, humidity_pct=reading.humidity_pct.value,
                                   mq2_adc=reading.mq2_adc.value, flame_adc=reading.flame_adc.value)))
            print(encode(dict(room=item.silent_room or rt.confirmed.event.reading.room,
                              severity=snap.severity, health=snap.health,
                              verified=bool(rt.confirmed), incident=snap.incident_id, **details,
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
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--port", help="select an existing USB gateway if multiple ports match")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check-state", action="store_true", help="read-only site preflight, no port or viewer")
    parser.add_argument("--inspect-rom", metavar="COMx|mounted|bench",
                        help="ESP1 read-only ROM inspection. bench requires separate H5.3-C authorization")
    parser.add_argument("--recover-rom", metavar="COMx|mounted", help="supervised local restart with ESP1 in manual ROM")
    parser.add_argument("--handoff-wireless", action="store_true", help="approved exclusive mounted RTDB handoff")
    parser.add_argument("--pilot",action="store_true",help="verified provider time and 20-second routine Wi-Fi publication")
    parser.add_argument("--commission", type=Path, help="separately approved operational plan, disables local web")
    parser.add_argument("--relay", type=Path, help="Firebase engine account settings for the pinned RTDB transport")
    args = parser.parse_args()
    if args.pilot and (not args.commission or not args.relay or args.port or args.inspect_rom or args.check_state):
        parser.error("pilot requires a commissioned Wi-Fi receiver")
    if args.inspect_rom is not None and (not args.inspect_rom or args.recover_rom is not None
                                         or args.check_state or args.commission or args.relay or args.port):
        parser.error("use --inspect-rom COMx, mounted or bench alone")
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/C3D-ESP1"
    if args.handoff_wireless and (args.recover_rom!="mounted" or not args.commission or not args.relay
                                  or args.check_state or args.inspect_rom or args.port):
        parser.error("wireless handoff requires mounted ROM, commission and relay only")
    if args.recover_rom and not args.handoff_wireless and (args.check_state or args.commission or args.relay or args.port):
        parser.error("recovery requires only ESP1 in manual ROM, followed by the sole verified USB gateway")
    with recovery.owner(root):
        run(root, parser, args, password, seconds, report)


def run(root, parser, args, password, seconds, report):
    work = root/"working"
    local, keys = registration(root)
    before = recovery.snapshot(root, local, keys)
    if args.inspect_rom:
        if args.inspect_rom == "bench":
            from gateway_diagnostic import run as bench_inspection
            return bench_inspection(root, local, keys, before, board="ESP1")
        port = mounted_port() if args.inspect_rom == "mounted" else args.inspect_rom
        return recovery.diagnose(root, local, keys, before, port)
    if args.check_state:
        recovery.release(root)
        print(encode(dict(preflight="passed", port_opened=False, room=local.rooms[0],
                          local=before.local.summary(), wireless=before.wireless.summary(),
                          legacy_first=before.first, trusted_minimum=before.minimum(),
                          inspections=before.records)))
        return
    if not args.recover_rom:
        expected = before.resume(bool(args.commission))
    if before.transfers and not (args.commission and args.relay):
        raise ValueError("supervised reservation required")
    plan = commissioned(args.commission, local) if args.commission else None
    binding = plan.binding if plan else local
    if plan and binding != before.pinned:
        raise ValueError("binding mismatch")
    if args.pilot:
        from detection_engine.pilot import preflight
        plan = preflight(plan)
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
        if args.pilot:
            relay.check_access()
            print("Engine access confirmed. No device frame processed.",flush=True)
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
    if recovery.snapshot(root, local, keys) != before:
        raise ValueError("checkpoint hold")
    approval_until = None
    if args.recover_rom:
        mounted = args.recover_rom == "mounted"
        port = mounted_port() if mounted else args.recover_rom
        approved = recovery.authorize(root, local, keys, before, port, mounted=mounted, wireless=args.handoff_wireless)
        expected = approved.floor+1
        approval_until = time.monotonic()+300
        if args.handoff_wireless:
            print("Disconnect USB. With all power removed restore approved run links. Leave both boards off.")
            if input("Type WIRELESS when ready for shared wall power only: ")!="WIRELESS":
                raise ValueError("gateway hold")
        else:
            print(f"Recorded floor {expected-1}. Unplug ESP1. Connect only verified ESP-M. Keep ESP1 off.")
            if mounted:
                print("With USB and charger disconnected restore ESP1 run links. Keep ESP-M electrically "
                      "isolated from the breadboard before connecting its USB. Stop if uncertain.")
            if input("Type GATEWAY when ready: ") != "GATEWAY":
                raise ValueError("gateway hold")
            gateway_port = wait_for_gateway(approval_until)
            if mounted:
                args.port = gateway_port
            print(f"Gateway adapter {gateway_port}. Waiting for MainUnit heartbeat and FG3 proof.", flush=True)
        if recovery.snapshot(root, local, keys) != approved:
            raise ValueError("checkpoint hold")
    origin = time.time()-float(anchor.read_text())
    if not math.isfinite(origin) or origin < 0:
        raise ValueError("clock hold")
    cfg = Config(binding=binding, database=db, telemetry_every=1, continuity=True, timeout=.25, retries=0)
    runtime = CommissionedRuntime if plan else LocalViewerRuntime
    with runtime(cfg, keys) as rt:
        room, = binding.rooms
        prior = before.wireless if plan else before.local
        if (rt.gate.heads.get(room) != prior.head or rt.store.session != prior.session+1
                or rt.store.unresolved(room) or any(state.clock >= origin for state in rt.monitor.rooms.values())):
            raise ValueError("checkpoint hold")
        rt.gateway_link = "Waiting for MainUnit"
        held = plan and plan.budget.usage().get("unreconciled_hold")
        if plan:
            rt.store.transport = "rtdb" if relay else "usb"
            rt.store.pilot = args.pilot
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
            if args.handoff_wireless:
                print(f"After Firebase relay connected, power both once from the wall supply only. Expected {expected}.")
            elif args.recover_rom:
                print(f"After MainUnit connected, power ESP1 once. Expected generation {expected}.")
            consume(rt, delivery_after_hold(plan, rt, stream) if held else stream, expected, update, seconds, report,
                    peer=(before.local if plan else before.wireless).head, approval_until=approval_until)
            print("Verified observations:", rt.counts["fg3_verified"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Monitoring stopped. Checkpoint retained.")
    except InspectionHold as exc:
        sys.exit(f"{exc} Hold. Preserve the registration and checkpoint.")
    except PendingReservationHold as exc:
        sys.exit(exc.diagnostic)
    except Exception as exc:
        if str(exc) == "isolation hold":
            sys.exit("Mounted service stopped before serial access. Confirm isolation and one ESP1 CP210x.")
        if str(exc) == "inspected floor changed":
            sys.exit("Mounted recovery stopped before approval. Reconcile the changed floor.")
        if str(exc) == "recovery approval expired":
            sys.exit("Reservation hold. Approval expired before the first verified commit. Run --check-state.")
        if str(exc) in ("supervised reservation required", "reservation mismatch"):
            sys.exit("Reservation hold at startup. Run --check-state and follow H4.15 supervised ROM recovery. "
                     "Do not use a packet generation.")
        if str(exc) in ("authentication hold", "checkpoint hold", "gateway hold", "reservation check failed",
                        "checkpoint requires SQLite reconciliation"):
            sys.exit(f"Monitoring stopped ({exc}). Preserve both checkpoints and the registration.")
        sys.exit(f"Monitoring stopped ({type(exc).__name__}). Preserve the registration and checkpoint.")
