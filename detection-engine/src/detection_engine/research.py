"""Offline research only. Split entire runs before deriving any windows."""
from dataclasses import dataclass
import importlib.metadata
from pathlib import Path
import platform
from time import perf_counter

import numpy as np

from .advisory import CLASSES, FORMAT, SCHEMA, eligible, load, screen, vector
from .contract import Source
from .corpus import NOTICE, digest, read_runs, save
from .fusion import Severity
from .monitor import Monitor
from .settings import Polarity, Settings
from .stream import decode

CFG = Settings(polarity=Polarity.FALLING)
CANDIDATES = ((20, 6), (32, 9))
THRESHOLDS = (0.25, 0.45, 0.65, 0.8)


@dataclass
class Batch:
    x: np.ndarray
    y: np.ndarray
    available: np.ndarray
    interruptions: np.ndarray
    rules: np.ndarray
    support: np.ndarray
    watches: np.ndarray
    degraded: np.ndarray
    times: np.ndarray
    groups: list[dict]


def extract(directory: Path, split: str) -> Batch:
    rows, groups = [], []
    ids, rooms, seeds = set(), set(), set()
    for run in read_runs(directory, split):
        if run["room"] in rooms or run["run"] in ids or run["seed"] in seeds:
            raise ValueError("repeated group")
        seeds.add(run["seed"])
        ids.add(run["run"])
        rooms.add(run["room"])
        monitor = Monitor(CFG)
        src = Source(run["run"], True)
        begin = len(rows)
        scheduled = run.pop("rows")
        for at, raw, delivered, target in scheduled:
            if type(target) is not int or target not in (0, 1):
                raise ValueError("expected binary target")
            if not delivered:
                monitor.tick(src, run["room"], at)
                continue
            event, = decode(src, [raw.encode("ascii")])
            if not event.reading or event.reading.room != run["room"]:
                raise ValueError("bad corpus telemetry")
            snap = monitor.observe(event, at)
            if not snap:
                raise ValueError("unexpected ordering")
            broken = len(rows) == begin or bool({"GAP", "ROLLOVER_GAP", "POSSIBLE_RESTART",
                                                  "COMMUNICATION_RESTORED"} & set(snap.reasons))
            rows.append((vector(snap), target, eligible(snap), broken,
                         snap.severity in (Severity.CRITICAL, Severity.WARNING),
                         bool(snap.fusion.contributors), bool(snap.incident_id),
                         snap.health == "DEGRADED", at))
        groups.append(dict(run, begin=begin, end=len(rows), lost=len(scheduled) > len(rows)-begin))
    if not rows:
        raise ValueError("empty partition")
    return Batch(*(np.asarray(column) for column in zip(*rows)), groups)


def _matrix(x):
    x = np.asarray(x)
    if (x.ndim != 2 or not x.shape[1] or x.dtype.kind not in "iuf"
            or not np.isfinite(x).all()):
        raise ValueError("expected finite imputed matrix")
    return x.astype(float, copy=False)


def fit_forest(x, y, count, depth, seed, columns=None):
    """Bootstrap CART with random subspaces and train-only histogram cut points."""
    x, y = _matrix(x), np.asarray(y)
    if (not len(x) or y.shape != (len(x),) or y.dtype.kind not in "biuf"
            or not ((y == 0) | (y == 1)).all()):
        raise ValueError("expected one binary label per row")
    if (type(count) is not int or not 1 <= count <= 128
            or type(depth) is not int or not 0 <= depth <= 16
            or type(seed) is not int or seed < 0):
        raise ValueError("invalid forest configuration")
    rng = np.random.default_rng(seed)
    columns = np.asarray(columns if columns is not None else range(x.shape[1]))
    if (columns.ndim != 1 or not columns.size or columns.dtype.kind not in "iu"
            or len(np.unique(columns)) != len(columns)
            or columns.min() < 0 or columns.max() >= x.shape[1]):
        raise ValueError("invalid feature subset")
    cuts, encoded = {}, {}
    for col in columns:
        values = x[:, col]
        # Scale only extreme columns to keep interpolation and sums finite.
        scale = 4 if np.max(np.abs(values)) > np.finfo(float).max / 2 else 1
        levels = np.unique(np.quantile(values / scale, np.linspace(0, 1, 65)))
        edges = (levels[:-1] + levels[1:]) / 2 * scale
        # Adjacent floats may round the midpoint up, losing the right bin.
        edges = np.where(edges >= levels[1:] * scale, levels[:-1] * scale, edges)
        cuts[col] = edges
        encoded[col] = np.searchsorted(edges, x[:, col], side="left")
    importance = np.zeros(x.shape[1])
    trees = []
    for _ in range(count):
        nodes = []

        def split(idx, remaining):
            n = len(idx)
            positives = int(y[idx].sum())
            pos = len(nodes)
            if pos >= 4095:
                raise ValueError("tree exceeds portable node limit")
            nodes.append([positives / n])
            if not remaining or n < 12 or positives in (0, n):
                return pos
            best, choice = 0, None
            m = max(1, int(len(columns)**0.5))
            for c in rng.choice(columns, m, replace=False):
                if not len(cuts[c]):
                    continue
                bins = encoded[c][idx]
                size = len(cuts[c]) + 1
                left = np.bincount(bins, minlength=size).cumsum()[:-1]
                good = (left >= 6) & (left <= n-6)
                if not good.any():
                    continue
                hits = np.bincount(bins, weights=y[idx], minlength=size).cumsum()[:-1]
                # Reduction of weighted Gini impurity, omitting a common factor of 2.
                gain = (hits*n-left*positives)**2 / np.maximum(1, left.astype(float)*(n-left)*n)
                gain[~good] = 0
                b = int(gain.argmax())
                if gain[b] > best:
                    best, choice = gain[b], (int(c), b)
            if choice is None:
                return pos
            c, b = choice
            importance[c] += best
            mask = encoded[c][idx] <= b
            left = split(idx[mask], remaining-1)
            right = split(idx[~mask], remaining-1)
            nodes[pos] = [c, float(cuts[c][b]), left, right]
            return pos

        split(rng.integers(len(y), size=len(y)), depth)
        trees.append(nodes)
    return trees, (importance / max(importance.sum(), 1e-12)).tolist()


def predict(trees, x):
    """Independent vectorized scorer for training and export parity tests."""
    x = _matrix(x)
    if not trees:
        raise ValueError("empty forest")
    scores = np.zeros(len(x))
    for tree in trees:
        pending = [(0, np.arange(len(x)))]
        while pending:
            node, idx = pending.pop()
            item = tree[node]
            if len(item) == 1:
                scores[idx] += item[0]
            else:
                c, cut, l, r = item
                mask = x[idx, c] <= cut
                pending.extend(((l, idx[mask]), (r, idx[~mask])))
    return scores / len(trees)


def decision(batch, scores, threshold):
    ml, hybrid, streak = [], [], 0
    for rule, support, ok, cut, score in zip(batch.rules, batch.support, batch.available,
                                             batch.interruptions, scores, strict=True):
        result, streak = screen(bool(rule), bool(support), score if ok else None,
                                threshold, streak, cut)
        ml.append(result.ml_review)
        hybrid.append(result.hybrid_review)
    return np.asarray(ml), np.asarray(hybrid)


def f1(y, guess):
    return float(2 * np.sum(guess & (y == 1)) / max(1, int(y.sum()+guess.sum())))


def compare(batch, result):
    table = {}
    for scenario in ("cooking", "optical", "noise", "saturation"):
        groups = [g for g in batch.groups if g["scenario"] == scenario]
        table[scenario] = {name: sum(bool(pred[g["begin"]:g["end"]].any()) for g in groups)
                           for name, pred in result.items()}
        table[scenario]["runs"] = len(groups)
    return table


def train(directory: Path, output: Path, seed: int = 104):
    start = perf_counter()
    tr, val = extract(directory, "train"), extract(directory, "validation")
    for key in ("run", "room", "seed"):
        if {g[key] for g in tr.groups} & {g[key] for g in val.groups}:
            raise ValueError("overlap across partitions")
    fill = np.nanmedian(tr.x, axis=0)
    x, v = (np.where(np.isnan(a), fill, a) for a in (tr.x, val.x))
    best = -1
    trials = []
    for count, depth in CANDIDATES:
        trees, importance = fit_forest(x, tr.y, count, depth, seed)
        scores = predict(trees, v)
        for cutoff in THRESHOLDS:
            ml, hybrid = decision(val, scores, cutoff)
            score = f1(val.y, ml)
            trial = dict(count=count, depth=depth, cutoff=cutoff, ml_f1=score,
                         hybrid_f1=f1(val.y, hybrid))
            trials.append(trial)
            if score > best:
                best, chosen, forest, imp = score, trial, trees, importance
                selected_scores, selected_ml, selected_hybrid = scores, ml, hybrid
    # Refit an instantaneous-only ablation on the identical training rows.
    cols = [i for i in range(len(SCHEMA)) if i % 8 in (0, 1)]
    ablation, _ = fit_forest(x, tr.y, chosen["count"], chosen["depth"], seed, cols)
    quick, _ = decision(val, predict(ablation, v), chosen["cutoff"])
    info = dict(notice=NOTICE, format=FORMAT, features=SCHEMA, classes=CLASSES,
                polarity="falling", rule_version=CFG.version, fill=fill.tolist(),
                threshold=chosen["cutoff"], selected=chosen, seed=seed, min_leaf=6,
                train_rows=len(x), validation_rows=len(v),
                dataset_manifest_sha256=digest(directory / "manifest.json"),
                corpus_hashes={s: digest(directory / (s + ".jsonl")) for s in ("train","validation")},
                python=platform.python_version(),
                versions={n: importlib.metadata.version(n) for n in
                          ("numpy", "pandas", "scikit-learn", "joblib", "psutil")},
                importance=dict(zip(SCHEMA, imp)), implementation="numpy-histogram-cart-v1")
    output.mkdir(parents=True, exist_ok=False)
    model = output / "forest.model.json"
    save(model, dict(info, trees=forest))
    pin = digest(model)
    check = load(model, pin)
    np.testing.assert_allclose([check.score(row) for row in val.x], selected_scores,
                               rtol=0, atol=1e-12)
    validation = dict(notice=NOTICE, sha256=pin, selected=chosen, trials=trials,
                      rule_f1=f1(val.y, val.rules), raw_missing_only_f1=f1(val.y, quick),
                      nuisance_runs=compare(val, {"watch_or_above": val.watches, "rule": val.rules,
                                                  "ml": selected_ml, "hybrid": selected_hybrid}),
                      elapsed_s=round(perf_counter()-start, 4))
    save(output / "metadata.json", info)
    save(output / "selection.json", validation)
    return validation
