"""Run Day 02 B in separate, write-once generation, selection and final phases."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .advisory import load
from .corpus import NOTICE, digest, save
from .day2_metrics import choose, summarize
from .research import CFG
from .stress import generate, read

PIN = "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"
DEVELOPMENT = ("development", "validation")


def fingerprint(root):
    sources = Path(__file__).parent
    return dict(model=PIN, settings=asdict(CFG), manifest=digest(root/"data/manifest.json"),
                source={p.name: digest(p) for p in sorted(sources.glob("*.py"))})


def evaluate(root, model, final=False):
    forest = load(model, PIN)
    lock = root/"selection.json"
    identity = fingerprint(root)
    if final:
        decision = json.loads(lock.read_text())
        if (decision["identity"] != json.loads(json.dumps(identity)) or
                any(digest(root/f"{s}.json") != decision["results"][s] for s in DEVELOPMENT)):
            raise ValueError("experiment changed after selection")
        saved = {s: json.loads((root/f"{s}.json").read_text()) for s in DEVELOPMENT}
        if choose(saved) != (decision["selected"], decision["gates"]):
            raise ValueError("selection inconsistent with development results")
        splits = ("final", "shift")
        policies = tuple(dict.fromkeys(("original", decision["selected"])))
        # Mark consumption before any final inference, even on partial failure.
        save(root/"consumed.json", dict(notice=NOTICE, selection=digest(lock), splits=splits))
    else:
        splits = DEVELOPMENT
        policies = ("original", "persistent", "corroborated")
        if lock.exists() or (root/"consumed.json").exists():
            raise ValueError("already selected")
    results = {}
    for split in splits:
        result = summarize(read(root/"data", split), forest, policies)
        result.update(split=split, model=PIN, manifest=identity["manifest"])
        results[split] = result
        save(root/f"{split}.json", result)
        print(split, "detected / events, nuisance, duplicates, delay p50, p95")
        for name, arm in result["arms"].items():
            print(name, arm["detected"], "/", arm["events"], arm["nuisance"],
                  arm["duplicates"], arm["delay_s"].get("p50"), arm["delay_s"].get("p95"))
    hashes = {s: digest(root/f"{s}.json") for s in splits}
    if fingerprint(root) != identity:
        raise ValueError("source or inputs changed during evaluation")
    if final:
        save(root/"paired.json", dict(notice=NOTICE, selection=digest(lock), results=hashes))
    else:
        selected, gates = choose(results)
        save(lock, dict(notice=NOTICE, selected=selected, gates=gates, identity=identity,
                        results=hashes))
        print("selected", selected, gates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=NOTICE)
    parser.add_argument("phase", choices=("generate", "select", "final"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--model", type=Path, default=Path("generated/lab/fit/forest.model.json"))
    args = parser.parse_args()
    print(NOTICE)
    if args.phase == "generate":
        generate(args.root/"data")
    else:
        evaluate(args.root, args.model, args.phase == "final")
