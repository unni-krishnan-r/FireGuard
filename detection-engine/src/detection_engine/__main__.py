"""Offline demonstrations and explicitly selected Gateway acquisition."""
import argparse
import sys
from collections import Counter

from .contract import Kind, Quality, Source
from .sources import FAULTS, ROOMS, simulate
from .stream import ingest


def main() -> None:
    from .lab import COMMANDS, main as lab_main
    if sys.argv[1:2] and sys.argv[1] in COMMANDS:
        lab_main(sys.argv[1:])
        return
    if sys.argv[1:2] and sys.argv[1] in ("dataset", "run", "stress"):
        from .offline import main as offline_main
        offline_main(sys.argv[1:])
        return
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="Also available: dataset run stress " + " ".join(COMMANDS))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cycles", type=int, default=12)
    parser.add_argument("--rooms", nargs="+", default=ROOMS)
    parser.add_argument("--scenario", choices=(*FAULTS, "mixed"), default="mixed")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--realtime", action="store_true")
    args = parser.parse_args()
    counts = Counter()
    anomalies = Counter()
    unavailable = 0
    try:
        for event in ingest(Source("demo", True), simulate(**vars(args))):
            counts[event.kind] += 1
            if event.kind == Kind.ACCEPTED and event.reading:
                unavailable += sum(m.quality == Quality.UNAVAILABLE
                                   for m in event.reading.measurements)
                if event.continuity not in ("first", "next", "rollover"):
                    anomalies[event.continuity] += 1
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Synthetic only | {args.scenario} | seed {args.seed} | {len(args.rooms)} rooms")
    print(f"Accepted records: {counts[Kind.ACCEPTED]}")
    print(f"Unavailable measurements: {unavailable}")
    print(f"Invalid records: {counts[Kind.INVALID]}")
    print(f"Malformed records: {counts[Kind.MALFORMED]}")
    print(f"Disconnects: {counts[Kind.DISCONNECT]}")
    print(f"Continuity anomalies: {anomalies.total()} {dict(sorted(anomalies.items()))}")


if __name__ == "__main__":
    main()
