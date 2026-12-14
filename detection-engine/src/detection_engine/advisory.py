"""Portable inference only. No pickle, dynamic code, or automatic trust in a sidecar."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
from pathlib import Path

from .fusion import Health, Severity
from .monitor import Snapshot
from .settings import Sensor

FORMAT = "fireguard-forest-1"
CLASSES = ["other_script", "fire_like_script"]
FIELDS = ("value", "missing", "stuck", "rail", "mean", "dispersion", "trend", "change")
SCHEMA = [f"{s.value}.{key}" for s in Sensor for key in FIELDS]
MAX_BYTES = 8_000_000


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
        for tree in self.trees:
            if not isinstance(tree, list) or not 1 <= len(tree) <= 4095:
                raise ValueError("invalid tree size")
            depths = {0: 0}
            for i, node in enumerate(tree):
                if i not in depths or depths[i] > 16 or not isinstance(node, list):
                    raise ValueError("unreachable or too deep")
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
        values = [fill if math.isnan(x) else x for x, fill in zip(row, self.fill, strict=True)]
        total = 0.0
        for tree in self.trees:
            node = tree[0]
            while len(node) != 1:
                col, cut, left, right = node
                node = tree[left if values[col] <= cut else right]
            total += node[0]
        return total / len(self.trees)


def load_verified(path: Path, trusted_hash: str) -> tuple[Forest, dict]:
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), trusted_hash):
        raise ValueError("untrusted model")
    try:
        data = json.loads(raw)
        return Forest(data, trusted_hash), data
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
           previous: int, interrupted: bool) -> tuple[Advice, int]:
    streak = 0 if interrupted else previous
    streak = min(2, streak + 1) if score is not None and score >= threshold else 0
    ml = streak == 2
    return Advice(score, ml, rule, rule or (ml and support)), streak


class Advisor:
    """ML can suggest review but cannot mutate the monitor's incident or severity."""

    def __init__(self, model: Forest | None):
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
        support = bool(snap.fusion and snap.fusion.contributors)
        interrupted = snap.health in (Health.STALE, Health.OFFLINE) or bool(
            {"GAP", "ROLLOVER_GAP", "POSSIBLE_RESTART", "COMMUNICATION_RESTORED"} & set(snap.reasons))
        advice, self.streaks[key] = screen(rule, support, score,
                                          self.model.threshold if self.model else 1,
                                          self.streaks.get(key, 0), interrupted)
        return advice
