"""Run the site's private commission in this process only."""
import json
import os
from pathlib import Path
import sys

import room_monitor


def report(message):
    try:
        path = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/engine.status"
        path.write_text(message, encoding="utf8")
    except OSError:
        pass


def launch():
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
    plan = json.loads((root/"commission.json").read_bytes())
    viewer = json.loads((root/"viewer.json").read_bytes())
    binding = plan["binding"]
    if (plan["project"] != "fireguard-2027" or plan["location"] != "asia-south1"
            or binding["destination"] != "fireguard-2027/asia-south1"
            or binding != viewer["session"]["binding"] or viewer["projectId"] != plan["project"]
            or Path(plan["ledger"]) != root/"project-quota.sqlite"):
        raise ValueError("unexpected commission")
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT", plan["project"])
    os.environ.setdefault("FIREGUARD_COMMISSION", binding["destination"]+"/"+binding["demo_id"])
    # Only an explicitly selected, independently reconciled restart can
    # advance the expected generation. room_monitor also checks the DB head.
    args = sys.argv[1:]
    extra = []
    if args:
        from section1_capture import _Protected, registration
        if len(args) != 2 or args[0] != "--confirmed-boot" or not args[1].isdecimal():
            raise ValueError("unknown launch options")
        expected = int(args[1])
        board = root/"C3D-ESP1"
        local, _ = registration(board)
        record = board/"working"/f"section2-confirmed-boot-{expected}.dpapi"
        if record.is_symlink() or record.is_junction():
            raise ValueError("invalid restart record")
        evidence = json.loads(_Protected(record).read_bytes())
        if (evidence["binding"] != local.public() or evidence["expected"] != expected
                or evidence["prior"] != expected-1 or not evidence["reason"]):
            raise ValueError("reservation mismatch")
        extra = ["--generation", str(expected)]
    sys.argv = [sys.argv[0], "--commission", str(root/"commission.json"), "--relay", str(root/"engine.json"), *extra]
    report("Starting receiver. Waiting for Engine password.")
    room_monitor.main(report=report)


if __name__ == "__main__":
    try:
        launch()
    except KeyboardInterrupt:
        report("Stopped by operator")
        print("Monitoring stopped. Checkpoint retained.")
    except Exception as exc:
        safe = {"reservation mismatch", "authentication hold", "checkpoint hold",
                "relay authorization or protocol hold", "clock hold", "unexpected commission"}
        message = "Monitoring stopped. " + (str(exc) if str(exc) in safe else type(exc).__name__)
        report(message)
        sys.exit(message)
