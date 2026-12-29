"""H5.1 pilot launcher. A plain invocation only checks the plan and cloud metadata."""
import argparse
import json
import os
from pathlib import Path
import sys

import room_monitor
from detection_engine.binding import _unique
from detection_engine.pilot import preflight
from section1_capture import registration


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("mode",choices=["check","handoff","resume"],nargs="?",default="check")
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
    if args.mode=="check":
        local,_ = registration(private/"C3D-ESP1")
        plan = room_monitor.commissioned(path,local)
        preflight(plan)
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
    except room_monitor.PendingReservationHold as exc:
        sys.exit(exc.diagnostic)
    except KeyboardInterrupt:
        sys.exit("Stopped. Preserve the checkpoint.")
    except Exception as exc:
        safe={"pilot clock hold","pilot metadata hold","pilot quota boundary","pilot budget hold",
              "isolation hold","inspected floor changed","supervised reservation required",
              "publication not approved","checkpoint hold","authentication hold","recovery approval expired"}
        sys.exit("Pilot stopped. "+(str(exc) if str(exc) in safe else type(exc).__name__))
