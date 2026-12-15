"""Offline experiments and explicit Gateway acquisition. No backend transport."""
import argparse
import logging
import json
from pathlib import Path
import sqlite3

from .advisory import REVIEW_POLICIES
from . import gateway
from .contract import Source
from .corpus import Design, NOTICE, generate, save
from .delivery import MockBackend
from .runtime import Config, Runtime, benchmark, replay_file, synthetic
from .scenarios import Plan, SCENARIOS, export
from .settings import Settings, Polarity

COMMANDS = ("corpus", "train", "evaluate", "runtime", "replay", "health", "demo", "benchmark",
            *gateway.COMMANDS)


def arguments(argv):
    if argv[0] in gateway.COMMANDS:
        return gateway.arguments(argv)
    p = argparse.ArgumentParser(description=NOTICE)
    cmd = argv[0]
    p.add_argument("command", choices=COMMANDS)
    if cmd in ("corpus", "train", "evaluate", "demo", "benchmark"):
        p.add_argument("--out", type=Path, required=cmd != "benchmark")
    if cmd in ("train", "evaluate"):
        p.add_argument("--data", type=Path, required=True)
    if cmd in ("runtime", "replay", "benchmark"):
        p.add_argument("--mode", choices=("rule", "hybrid"), default="rule")
    if cmd in ("runtime", "replay", "benchmark", "demo"):
        p.add_argument("--review-policy", choices=REVIEW_POLICIES, default="original",
                       help="experimental extra hybrid review gate, never changes rule severity")
    if cmd in ("demo", "runtime", "replay", "evaluate", "benchmark"):
        p.add_argument("--model", type=Path, required=cmd in ("demo", "evaluate"))
        p.add_argument("--sha256", default="", required=cmd in ("demo", "evaluate"))
    if cmd in ("replay", "runtime", "health"):
        p.add_argument("--db", type=Path, required=cmd == "health")
    if cmd == "replay":
        p.add_argument("--input", type=Path, required=True)
        p.add_argument("--source", required=True)
        p.add_argument("--synthetic", action="store_true")
        p.add_argument("--interval", type=float, default=2)
    if cmd in ("replay", "health"):
        p.add_argument("--optical", choices=("rising", "falling", "unknown"),
                       default="unknown" if cmd == "replay" else "falling")
    if cmd in ("benchmark", "runtime"):
        p.add_argument("--cycles", type=int, default=67000 if cmd == "benchmark" else 150)
        p.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=SCENARIOS)
    if cmd in ("benchmark", "runtime", "corpus"):
        p.add_argument("--seed", type=int, default=731 if cmd == "corpus" else 42)
    if cmd == "corpus":
        p.add_argument("--repetitions", nargs=3, type=int, default=(30, 8, 10))
    return p.parse_args(argv)


def run(a):
    cmd = a.command
    if cmd in gateway.COMMANDS:
        return gateway.run(a)
    if cmd == "corpus":
        return generate(a.out, Design(a.seed, tuple(a.repetitions)))
    if cmd == "train":
        from .research import train
        return train(a.data, a.out)
    if cmd == "evaluate":
        from .evaluation import evaluate
        return evaluate(a.data, a.model, a.sha256, a.out)
    cfg = Config(mode=getattr(a, "mode", "hybrid" if cmd == "demo" else "rule"),
                 review_policy=getattr(a, "review_policy", "original"),
                 model=getattr(a, "model", None), trusted_sha256=getattr(a, "sha256", ""),
                 settings=Settings(polarity=Polarity(getattr(a, "optical", "falling"))),
                 database=a.out/"state.sqlite" if cmd == "demo" else getattr(a, "db", None),
                 telemetry_every=50 if cmd == "demo" else 0)
    if cmd == "health":
        if not a.db.is_file():
            raise ValueError("database not found")
        with Runtime(cfg) as engine:
            report = engine.health()
            for field in ("requested", "effective", "review_policy", "counters", "status",
                          "source_state", "delivery", "inference_failures", "queue_depth"):
                del report[field]
            report["last_committed_health"] = engine.store.persisted_health()
            return dict(report, view="cold recovery preview, no scores or baseline restored")
    if cmd == "replay":
        inputs = replay_file(a.input, a.interval, source=Source(a.source, a.synthetic))
    else:
        names = ("normal", "fire_outage", "steam") if cmd == "demo" else a.scenarios
        plan = Plan(tuple((f"B1-F1-R{i+101}", name) for i, name in enumerate(names)),
                    getattr(a, "seed", 42), getattr(a, "cycles", 150))
        if cmd == "benchmark":
            result = benchmark(cfg, plan)
            if a.out:
                save(a.out, result)
            return result
        if cmd == "demo":
            a.out.mkdir(parents=True, exist_ok=False)
            export(plan, a.out/"dataset")
        inputs = synthetic(plan)
    with Runtime(cfg) as engine:
        engine.consume(inputs)
        if cmd == "demo":
            mock = MockBackend(failures=1)
            engine.store.deliver(mock, now=0)
            count = engine.store.deliver(mock, now=1, budget=10000)
            with (a.out/"mock.jsonl").open("x", encoding="utf8", newline="\n") as f:
                for msg in mock.received.values():
                    print(json.dumps(msg, allow_nan=False), file=f)
            result = dict(engine.health(), mock_acknowledged=count,
                          kinds=sorted({m["kind"] for m in mock.received.values()}))
            save(a.out/"summary.json", result)
            return result
        return engine.health()


def main(argv):
    logging.basicConfig(format="%(message)s")
    logging.getLogger("fireguard").setLevel(logging.INFO)
    try:
        print(json.dumps(run(arguments(argv)), indent=2, allow_nan=False))
    except KeyboardInterrupt:
        if argv[0] in gateway.COMMANDS:
            raise SystemExit("Stopped. Unsealed recordings are incomplete. Check the local checkpoint.")
        raise SystemExit("Stopped. Reopen the same checkpoint to resume.")
    except (ValueError, OSError, sqlite3.Error, OverflowError, KeyError, TypeError) as exc:
        if argv[0] in gateway.COMMANDS:
            raise SystemExit(f"Session stopped ({type(exc).__name__}). Check configuration, disk space, "
                             "new output paths, checkpoint and session integrity. "
                             "A missing manifest means incomplete recording.") from exc
        raise SystemExit(f"Offline command stopped ({type(exc).__name__}). "
                         "Check inputs, capacity, output paths and checkpoint compatibility.") from exc
