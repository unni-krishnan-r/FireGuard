"""Portable inference only. No pickle, dynamic code, or automatic trust in a sidecar."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
from numbers import Real
from pathlib import Path
import re

from .corpus import NOTICE
from .fusion import Health, Severity
from .monitor import Snapshot
from .settings import Sensor

FORMAT = "fireguard-forest-1"
CLASSES = ["other_script", "fire_like_script"]
FIELDS = ("value", "missing", "stuck", "rail", "mean", "dispersion", "trend", "change")
SCHEMA = [f"{s.value}.{key}" for s in Sensor for key in FIELDS]
MAX_BYTES = 8_000_000
REVIEW_POLICIES = ("original", "persistent", "corroborated")


def vector(snap: Snapshot) -> list[float]:
    result = []
    for s in Sensor:
        x = snap.features[s]
        row = (x.current.value, x.current.value is None, x.stuck, x.saturated,
               x.mean, x.dispersion, x.trend, x.change)
        result.extend(math.nan if v is None else float(v) for v in row)
    return result


def eligible(snap: Snapshot) -> bool:
    return (bool(snap.features) and "INVALID_RECORD" not in snap.reasons
            and sum(snap.features[s].usable for s in (Sensor.TEMP, Sensor.GAS, Sensor.OPTICAL)) >= 2)


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


class Forest:
    def __init__(self, data: dict, pin: str):
        if (data["format"] != FORMAT or data["features"] != SCHEMA
                or data["classes"] != CLASSES or data["polarity"] != "falling"
                or data["rule_version"] != "offline-experimental-1"):
            raise ValueError("incompatible forest")
        self.pin = pin
        self.threshold = data["threshold"]
        self.fill = data["fill"]
        self.trees = data["trees"]
        if (not finite(self.threshold) or not 0 < self.threshold < 1
                or not isinstance(self.fill, list) or len(self.fill) != len(SCHEMA)
                or not all(map(finite, self.fill))
                or not isinstance(self.trees, list) or not 1 <= len(self.trees) <= 128):
            raise ValueError("invalid model dimensions")
        self.max_depth = 0
        for tree in self.trees:
            if not isinstance(tree, list) or not 1 <= len(tree) <= 4095:
                raise ValueError("invalid tree size")
            depths = {0: 0}
            for i, node in enumerate(tree):
                if i not in depths or depths[i] > 16 or not isinstance(node, list):
                    raise ValueError("unreachable or too deep")
                self.max_depth = max(self.max_depth, depths[i])
                if len(node) == 1:
                    if not finite(node[0]) or not 0 <= node[0] <= 1:
                        raise ValueError("invalid leaf")
                    continue
                col, cut, left, right = node
                if type(col) is not int or not 0 <= col < len(SCHEMA) or not finite(cut):
                    raise ValueError("invalid split")
                for child in (left, right):
                    if type(child) is not int or not i < child < len(tree) or child in depths:
                        raise ValueError("invalid child")
                    depths[child] = depths[i] + 1

    def score(self, row: list[float]) -> float:
        if any(isinstance(x, bool) or not isinstance(x, Real) or math.isinf(x) for x in row):
            raise ValueError("expected numeric features or missing NaN")
        values = [fill if math.isnan(x) else x for x, fill in zip(row, self.fill, strict=True)]
        total = 0.0
        for tree in self.trees:
            node = tree[0]
            while len(node) != 1:
                col, cut, left, right = node
                node = tree[left if values[col] <= cut else right]
            total += node[0]
        return total / len(self.trees)


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def _validate_metadata(data, model):
    selected = data["selected"]
    hashes = data["corpus_hashes"]
    weights = data["importance"]
    versions = data["versions"]
    if (not isinstance(versions, dict)
            or not all(isinstance(v, str) and v.strip() for v in
                       (data["python"], versions["numpy"], *versions.values()))):
        raise ValueError("missing environment metadata")
    if (data["notice"] != NOTICE or data["implementation"] != "numpy-histogram-cart-v1"
            or type(data["seed"]) is not int or data["seed"] < 0
            or type(data["min_leaf"]) is not int or data["min_leaf"] != 6
            or any(type(data[k]) is not int or data[k] < 1 for k in ("train_rows", "validation_rows"))
            or type(selected["count"]) is not int or selected["count"] != len(model.trees)
            or type(selected["depth"]) is not int or not model.max_depth <= selected["depth"] <= 16
            or selected["cutoff"] != model.threshold
            or any(not finite(selected[k]) or not 0 <= selected[k] <= 1 for k in ("ml_f1", "hybrid_f1"))
            or not isinstance(hashes, dict) or set(hashes) != {"train", "validation"}
            or not all(re.fullmatch("[0-9a-f]{64}", h)
                       for h in (data["dataset_manifest_sha256"], *hashes.values()))
            or not isinstance(weights, dict) or set(weights) != set(SCHEMA)
            or not all(finite(w) and 0 <= w <= 1 for w in weights.values())):
        raise ValueError("invalid training metadata")


def load_verified(path: Path, trusted_hash: str) -> tuple[Forest, dict]:
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if (len(raw) > MAX_BYTES or not isinstance(trusted_hash, str) or not trusted_hash.isascii()
            or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), trusted_hash)):
        raise ValueError("untrusted model")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object, parse_float=_number,
                          parse_constant=_number)
        model = Forest(data, trusted_hash)
        _validate_metadata(data, model)
        return model, data
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError("model schema failed validation") from exc


def load(path: Path, trusted_hash: str) -> Forest:
    return load_verified(path, trusted_hash)[0]


@dataclass(frozen=True)
class Advice:
    score: float | None
    ml_review: bool
    rule_review: bool
    hybrid_review: bool


def screen(rule: bool, support: bool, score: float | None, threshold: float,
           previous: int, interrupted: bool, *, required: int = 2) -> tuple[Advice, int]:
    """Only the additional hybrid flag varies. ML comparison always uses two."""
    streak = 0 if interrupted else previous
    streak = min(required, streak + 1) if score is not None and score >= threshold else 0
    return Advice(score, streak >= 2, rule, rule or (streak >= required and support)), streak


class Advisor:
    """ML can suggest review but cannot mutate the monitor's incident or severity."""

    def __init__(self, model: Forest | None, policy: str = "original"):
        if policy not in REVIEW_POLICIES:
            raise ValueError("unknown review policy")
        self.policy = policy
        self.model = model
        self.failures = 0
        self.streaks = {}

    def advise(self, key: tuple, snap: Snapshot) -> Advice:
        score = None
        if self.model and eligible(snap):
            try:
                score = self.model.score(vector(snap))
                if not finite(score) or not 0 <= score <= 1:
                    raise ValueError("invalid score")
            except Exception:
                # Isolate even unexpected predictor errors from rule processing.
                # Never log raw exceptions or input values here.
                self.model = None
                self.failures += 1
                score = None
        rule = snap.severity in (Severity.WARNING, Severity.CRITICAL)
        contributors = snap.fusion.contributors if snap.fusion else ()
        support = bool(contributors)
        if self.policy != "original" and support and not rule:
            # Fusion deduplicates channels even if ABS, TREND and DEVIATION fire.
            usable = sum(snap.features[s].usable for s in contributors)
            support = usable >= (2 if self.policy == "corroborated" else 1)
        interrupted = snap.health in (Health.STALE, Health.OFFLINE) or bool(
            {"GAP", "ROLLOVER_GAP", "POSSIBLE_RESTART", "COMMUNICATION_RESTORED"} & set(snap.reasons))
        advice, self.streaks[key] = screen(rule, support, score,
                                          self.model.threshold if self.model else 1,
                                          self.streaks.get(key, 0), interrupted,
                                          required=3 if self.policy == "persistent" else 2)
        return advice
