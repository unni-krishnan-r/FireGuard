"""In-memory development workload. Run once per version in the same environment."""
import argparse
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from .advisory import eligible, vector
from .contract import Source
from .corpus import NOTICE, save
from .runtime import Config, Runtime, Input
from .settings import Polarity, Settings
from .stream import decode
from .stress import read


def inputs(run):
    source = Source(run["run"], True)
    for at, wire, delivered in run["rows"]:
        if delivered:
            event, = decode(source, [wire.encode("ascii")])
            yield Input(source, at, event)
        else:
            yield Input(source, at, silent_room=run["room"])


def measure(root, config):
    # Two repetitions of every family; each room is independent.
    items = [item for i, run in enumerate(read(root, "development")) if i < 48
             for item in inputs(run)]
    batch, inference = [], []
    with Runtime(config) as rt:
        model = rt.advisor.model
        rows = []
        for item in items:
            result = rt.process(item)
            if result and eligible(result[0]):
                rows.append(vector(result[0]))
        if not model or rt.advisor.failures:
            raise ValueError("invalid benchmark model")
    for _ in range(5):
        with Runtime(config) as rt:
            start = perf_counter_ns()
            for item in items:
                rt.process(item)
            batch.append((perf_counter_ns()-start)/1000/len(items))
            if rt.advisor.failures or rt.counts["inferences"] != len(rows):
                raise ValueError("unexpected score coverage")
        start = perf_counter_ns()
        for row in rows:
            model.score(row)
        inference.append((perf_counter_ns()-start)/1000/len(rows))
    return dict(notice=NOTICE, model=model.pin, inputs=len(items), scores=len(rows),
                policy=getattr(config, "review_policy", "original"),
                runtime_us=batch, median_runtime_us=median(batch),
                forest_us=inference, median_forest_us=median(inference))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=NOTICE)
    parser.add_argument("root", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("pin")
    parser.add_argument("out", type=Path)
    parser.add_argument("--policy")
    args = parser.parse_args()
    options = {"review_policy": args.policy} if args.policy else {}
    cfg = Config(mode="hybrid", settings=Settings(polarity=Polarity.FALLING),
                 model=args.model, trusted_sha256=args.pin, **options)
    save(args.out, measure(args.root, cfg))
