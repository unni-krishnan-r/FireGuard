"""Subcommands for synthetic-only offline experiments."""
import argparse
import json
from pathlib import Path

from .pipeline import execute, run_to_path
from .scenarios import Plan, SCENARIOS, export


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["dataset", "run", "stress"])
    parser.add_argument("--scenarios", choices=SCENARIOS, nargs="+")
    parser.add_argument("--rooms", nargs="+", help="one identifier per scenario")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cycles", type=int)
    parser.add_argument("--start", type=int, default=36)
    parser.add_argument("--stop", type=int, default=78, help="exclusive event tick")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--jitter", type=float, default=0.0, help="max positive jitter in seconds")
    parser.add_argument("--strength", type=float, default=1.0)
    parser.add_argument("--optical", choices=["falling", "rising"], default="falling",
                        help="synthetic convention only")
    parser.add_argument("--output", type=Path, help="new dataset directory or new events JSONL")
    args = parser.parse_args(argv)
    defaults = {"dataset": SCENARIOS, "run": ("fire",), "stress": SCENARIOS}
    names = args.scenarios or defaults[args.command]
    rooms = args.rooms or [f"B1-F1-R{101+i}" for i in range(len(names))]
    cycles = args.cycles if args.cycles is not None else (7000 if args.command == "stress" else 360)
    try:
        plan = Plan(tuple(zip(rooms, names, strict=True)), args.seed, cycles,
                    args.interval, args.start, args.stop, args.jitter, args.strength, args.optical)
        if args.command == "dataset":
            if not args.output:
                parser.error("dataset requires --output DIRECTORY")
            summary = export(plan, args.output)
        elif args.output:
            summary = run_to_path(plan, args.output)
        else:
            summary = execute(plan)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(summary, indent=2, sort_keys=True))
