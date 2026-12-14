"""Held-out evaluation. See docs/evaluation-protocol.md for frozen definitions."""
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .advisory import CLASSES, load_verified
from .corpus import NOTICE, digest, read_runs, save
from .research import compare, decision, extract, fit_forest, predict


def classification(y, flag):
    cm = np.bincount(2*y + flag.astype(int), minlength=4).reshape((2, 2))
    rows = {}
    for i, label in enumerate(CLASSES):
        hit = int(cm[i, i])
        n = int(cm[i].sum())
        pos = int(cm[:, i].sum())
        rows[label] = dict(precision=hit/max(pos, 1), recall=hit/max(n, 1),
                           f1=2*hit/max(n+pos, 1), support=n)
    for name, weights in (("macro", [1, 1]), ("weighted", cm.sum(axis=1))):
        rows[name] = {k: sum(rows[c][k] * int(w) for c, w in zip(CLASSES, weights))
                      / max(1, int(sum(weights))) for k in ("precision", "recall", "f1")}
    return {"matrix": cm.tolist(), "report": rows}


def distribution(values):
    if not values:
        return {"count": 0}
    return dict(count=len(values), mean=float(np.mean(values)),
                p50=float(np.median(values)), p95=float(np.percentile(values, 95)),
                maximum=float(max(values)))


def incidents(batch, flags, groups):
    latencies, durations = [], []
    duplicates = nuisance = positives = 0
    hours = sum(g["duration"] for g in groups)/3600
    for g in groups:
        a, b = g["begin"], g["end"]
        times = batch.times[a:b]
        edges = np.diff(np.r_[0, flags[a:b], 0])
        starts = times[np.flatnonzero(edges == 1)]
        stops = np.r_[times, g["duration"]][edges == -1]
        durations.extend(stops - starts)
        matches = [t for t in starts if g["positive"] and g["start"] <= t < g["stop"]]
        if matches:
            latencies.append(float(matches[0] - g["start"]))
            duplicates += len(matches) - 1
        nuisance += len(starts) - len(matches)
        positives += int(g["positive"])
    return dict(events=positives, detected=len(latencies), missed=positives-len(latencies),
                duplicates=duplicates, nuisance=nuisance, hours=hours,
                nuisance_per_room_hour=nuisance/hours if hours else None,
                latency_s=distribution(latencies), duration_s=distribution(durations))


def plot(path: Path, metrics: dict):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="940" height="380">',
           '<rect width="100%" height="100%" fill="#102336"/>',
           '<g font-family="Segoe UI, sans-serif" font-size="16" fill="#f1f5f9">',
           '<text x="28" y="36" font-size="22">FireGuard • Held-out scripted runs</text>',
           '<text x="28" y="66" fill="#ffcf89">' + NOTICE + '</text>',
           '<text x="160" y="108">Positive-class F1</text>',
           '<text x="550" y="108">Event recall</text>']
    for i, (name, result) in enumerate(metrics.items()):
        ev = result["episodes"]
        y = 141 + i*39
        svg.append(f'<text x="28" y="{y}">{name}</text>')
        scores = (result["records"]["report"][CLASSES[1]]["f1"], ev["detected"]/max(ev["events"], 1))
        for x, value, color in zip([160, 550], scores, ["#59d4c1", "#95b5ff"]):
            svg.append(f'<rect x="{x}" y="{y-14}" width="275" height="15" fill="#32495e"/>'
                       f'<rect x="{x}" y="{y-14}" width="{275*value}" height="15" fill="{color}"/>'
                       f'<text x="{x+286}" y="{y}">{value:.3f}</text>')
    path.write_text("".join(svg) + "</g></svg>", encoding="utf8")


def tradeoff(path: Path, metrics: dict):
    """Compare review costs on separate scales with a common zero in each panel."""
    names = {"rule": "Rules", "ml": "ML only", "hybrid": "Hybrid"}
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="940" height="312" viewBox="0 0 940 312">',
           '<rect width="100%" height="100%" fill="#102336"/>',
           '<g font-family="Segoe UI, sans-serif" font-size="16" fill="#f1f5f9">',
           '<text x="28" y="36" font-size="22">FireGuard • Review timing and nuisance episodes</text>',
           '<text x="28" y="66" fill="#ffcf89">' + NOTICE + '</text>']
    for x, title, color, values in (
        (160, "Median delay (simulated seconds)", "#59d4c1",
         [metrics[m]["episodes"]["latency_s"].get("p50") for m in names]),
        (550, "Nuisance starts per room-hour", "#ffc090",
         [metrics[m]["episodes"]["nuisance_per_room_hour"] for m in names]),
    ):
        svg.append(f'<text x="{x}" y="108">{title}</text>')
        scale = max([v for v in values if v is not None] + [1e-9])
        for i, (name, value) in enumerate(zip(names.values(), values)):
            y = 150 + i*43
            if x == 160:
                svg.append(f'<text x="28" y="{y}">{name}</text>')
            if value is None:
                svg.append(f'<text x="{x}" y="{y}">No observations</text>')
                continue
            svg.append(f'<rect x="{x}" y="{y-14}" width="{275*value/scale}" height="15" fill="{color}"/>'
                       f'<text x="{x+286}" y="{y}">{value:.2f}</text>')
    svg.append('<text x="28" y="285">Delay uses matched events only. Rate uses total scheduled room-hours.</text>')
    path.write_text("".join(svg) + "</g></svg>", encoding="utf8")


def evaluate(directory: Path, model: Path, pin: str, output: Path):
    start = perf_counter()
    forest, info = load_verified(model, pin)
    if digest(directory/"manifest.json") != info["dataset_manifest_sha256"]:
        raise ValueError("dataset manifest does not match the training record")
    # Fit only the prespecified simple comparator on training. No test fitting.
    train = extract(directory, "train")
    x = np.where(np.isnan(train.x), forest.fill, train.x)
    stump, _ = fit_forest(x, train.y, 1, 1, info["seed"])
    batch = extract(directory, "test")
    keys = ("run", "room", "seed")
    held_out = {key: {g[key] for g in batch.groups} for key in keys}
    if any(len(group) != len(batch.groups) for group in held_out.values()):
        raise ValueError("repeated test group")
    for g in train.groups:
        if any(g[key] in held_out[key] for key in keys):
            raise ValueError("test leakage")
    for g in read_runs(directory, "validation"):
        if any(g[key] in held_out[key] for key in keys):
            raise ValueError("validation and test overlap")
    test = np.where(np.isnan(batch.x), forest.fill, batch.x)
    then = perf_counter()
    scores = [forest.score(row) for row in batch.x]
    seconds = perf_counter() - then
    ml, hybrid = decision(batch, scores, forest.threshold)
    predictions = dict(majority=np.zeros(len(test), dtype=bool), stump=predict(stump, test) >= .5,
                       watch_plus=batch.watches, rule=batch.rules, ml=ml, hybrid=hybrid)
    parts = {}
    for key in ("lost", "shift", "unshifted"):
        groups = [g for g in batch.groups if (not g["shift"] if key == "unshifted" else g[key])]
        mask = np.zeros(len(test), dtype=bool)
        for g in groups:
            mask[g["begin"]:g["end"]] = True
        parts[key] = mask, groups
    metrics, records, events = {}, [], []
    for name, flags in predictions.items():
        rec = classification(batch.y, flags)
        ev = incidents(batch, flags, batch.groups)
        metrics[name] = dict(records=rec, episodes=ev,
                             degraded=classification(batch.y[batch.degraded], flags[batch.degraded]))
        for key, (mask, groups) in parts.items():
            metrics[name][key] = dict(records=classification(batch.y[mask], flags[mask]),
                                      episodes=incidents(batch, flags, groups))
        for key, row in rec["report"].items():
            records.append(dict(notice=NOTICE, mode=name, category=key, **row))
        for key in sorted({g["scenario"] for g in batch.groups}):
            subset = [g for g in batch.groups if g["scenario"] == key]
            stats = incidents(batch, flags, subset)
            events.append(dict(notice=NOTICE, mode=name, scenario=key,
                               **{k: v for k, v in stats.items() if not isinstance(v, dict)}))
    result = dict(notice=NOTICE, model_sha256=pin, test_sha256=digest(directory/"test.jsonl"),
                  rows=len(test), eligible=int(batch.available.sum()), runs=len(batch.groups),
                  inference_s=seconds, microseconds_per_row=1e6*seconds/len(test),
                  metrics=metrics, nuisance_runs=compare(batch, predictions),
                  importance=info["importance"], elapsed_s=perf_counter()-start)
    output.mkdir(parents=True, exist_ok=False)
    save(output/"metrics.json", result)
    pd.DataFrame(records).to_csv(output/"classes.csv", index=False)
    pd.DataFrame(events).to_csv(output/"episodes.csv", index=False)
    pd.DataFrame({"feature": list(info["importance"]), "importance": list(info["importance"].values()),
                  "notice": NOTICE}).sort_values("importance", ascending=False).to_csv(
                      output/"importance.csv", index=False)
    plot(output/"comparison.svg", metrics)
    tradeoff(output/"tradeoff.svg", metrics)
    return {k: result[k] for k in ("notice", "rows", "eligible", "inference_s", "runs", "elapsed_s")}
