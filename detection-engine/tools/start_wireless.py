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
    # The historical boot record is a lower bound, never a reusable permit.
    if sys.argv[1:]:
        raise ValueError("supervised reservation required")
    sys.argv = [sys.argv[0], "--commission", str(root/"commission.json"), "--relay", str(root/"engine.json")]
    report("Starting receiver. Waiting for Engine password.")
    room_monitor.main(report=report)


if __name__ == "__main__":
    try:
        launch()
    except KeyboardInterrupt:
        report("Stopped by operator")
        print("Monitoring stopped. Checkpoint retained.")
    except Exception as exc:
        safe = {"reservation mismatch", "authentication hold", "checkpoint hold", "supervised reservation required",
                "relay authorization or protocol hold", "clock hold", "unexpected commission"}
        message = "Monitoring stopped. " + (str(exc) if str(exc) in safe else type(exc).__name__)
        report(message)
        sys.exit(message)
