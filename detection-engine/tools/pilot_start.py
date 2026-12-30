"""H5.1 pilot launcher. A plain invocation only checks the plan and cloud metadata."""
import argparse
import json
import os
from pathlib import Path
import sys
from getpass import getpass
from queue import Empty
from threading import Thread
import time

import room_monitor
from detection_engine.binding import _unique
from detection_engine.pilot import preflight
from section1_capture import registration
from detection_engine.firebase_relay import Relay
from detection_engine.proof import decode_frame, Observation, order


def observe(relay, binding, keys, seconds=30):
    """Listen only. Skip the initial RTDB snapshot and never issue a challenge or commit."""
    reader = Thread(target=relay.reader, daemon=True)
    reader.start()
    until = time.monotonic() + seconds
    connection = head = None
    count = 0
    try:
        while time.monotonic() < until:
            if relay.fatal.is_set() or not reader.is_alive():
                raise ValueError("authentication hold")
            try:
                kind, raw, _, epoch = relay.events.get(timeout=.2)
            except Empty:
                continue
            if relay.failed.is_set() or epoch != relay.connection:
                continue
            if kind == "connected":
                connection, head, count = epoch, None, 0
                print("Engine read connected. Waiting for new uplink messages.", flush=True)
                continue
            if connection != epoch or kind != "frame":
                continue
            sample = decode_frame(raw, binding.source, keys)
            if not isinstance(sample, Observation):
                continue
            if not sample.authentic or sample.room != relay.room:
                raise ValueError("authentication hold")
            if head and (sample.cursor.generation != head.generation or order(head, sample.cursor) != "advance"):
                raise ValueError("non-advancing uplink")
            head = sample.cursor
            count += 1
            qualities = [m.quality.value for m in sample.event.reading.measurements]
            print("Signed uplink", relay.room, "sequence", head.seq, "channel quality", *qualities, flush=True)
            if count == 3:
                print("Three advancing signed frames. Fresh proof and physical reservation remain unverified.")
                return
        raise ValueError("insufficient uplink activity" if connection else "no relay connection")
    finally:
        relay.close()
        reader.join(.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("mode",choices=["check","observe","inspect-gateway","diagnose-gateway","handoff","resume"],
                        nargs="?",default="check")
    args = parser.parse_args()
    private = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
    path = private/"commission.json"
    config = json.loads(path.read_bytes(),object_pairs_hook=_unique)
    binding = config["binding"]
    if (config["project"]!="fireguard-2027" or binding["destination"]!="fireguard-2027/asia-south1"
            or config["location"]!="asia-south1" or Path(config["ledger"])!=private/"project-quota.sqlite"
            or binding!=json.loads((private/"viewer.json").read_bytes(),object_pairs_hook=_unique)["session"]["binding"]):
        raise ValueError("pilot registration hold")
    target = binding["destination"]+"/"+binding["demo_id"]
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT",config["project"])
    os.environ.setdefault("FIREGUARD_COMMISSION",target)
    if args.mode in ("inspect-gateway", "diagnose-gateway"):
        root = private/"C3D-ESP1"
        recovery = room_monitor.recovery
        with recovery.owner(root):
            local,keys = registration(root)
            before = recovery.snapshot(root,local,keys)
            if args.mode=="diagnose-gateway":
                from gateway_diagnostic import run
                return run(root, local, keys, before)
            return recovery.diagnose_gateway(root,local,keys,before,room_monitor.mounted_port("ESP-M"))
    if args.mode in ("check", "observe"):
        local,keys = registration(private/"C3D-ESP1")
        plan = room_monitor.commissioned(path,local)
        preflight(plan)
        if args.mode == "observe":
            if not sys.stdin.isatty():
                raise ValueError("interactive approval required")
            settings = json.loads((private/"engine.json").read_bytes(),object_pairs_hook=_unique)
            if set(settings) != {"api_key","email"}:
                raise ValueError("authentication hold")
            print("Read-only uplink check. No challenges, generation changes or publication.")
            relay = Relay(plan.binding, **settings, password=getpass("Firebase relay ENGINE password (hidden): "))
            return observe(relay, plan.binding, keys)
        print("Metadata and clock checks passed. No receiver, device or publication started.")
        return
    if not sys.stdin.isatty():
        raise ValueError("interactive approval required")
    print("This starts protected receiver commits and production publication to",binding["destination"])
    if input("Type PUBLISH "+binding["site"]+" to continue: ")!="PUBLISH "+binding["site"]:
        raise ValueError("publication not approved")
    sys.argv = [sys.argv[0],"--commission",str(path),"--relay",str(private/"engine.json"),"--pilot"]
    if args.mode=="handoff":
        sys.argv.extend(["--recover-rom","mounted","--handoff-wireless"])
    room_monitor.main()


if __name__=="__main__":
    try:
        main()
    except room_monitor.InspectionHold as exc:
        sys.exit(str(exc))
    except room_monitor.PendingReservationHold as exc:
        sys.exit(exc.diagnostic)
    except KeyboardInterrupt:
        sys.exit("Stopped. Preserve the checkpoint.")
    except Exception as exc:
        safe={"pilot clock hold","pilot metadata hold","pilot quota boundary","pilot budget hold",
              "isolation hold","inspected floor changed","supervised reservation required",
              "publication not approved","checkpoint hold","authentication hold","recovery approval expired",
              "non-advancing uplink","insufficient uplink activity","no relay connection"}
        sys.exit("Pilot stopped. "+(str(exc) if str(exc) in safe else type(exc).__name__))
