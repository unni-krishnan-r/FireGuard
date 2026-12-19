"""Robust per-room reference. Evaluate first, then conditionally commit."""
from collections import deque
from dataclasses import dataclass
from statistics import median

from .features import Features
from .settings import Sensor, Settings


@dataclass(frozen=True, slots=True)
class Reference:
    center: float
    scale: float

    def deviation(self, value: float) -> float:
        return (value - self.center) / self.scale


class Baseline:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.samples: deque[tuple[float, ...]] = deque(maxlen=cfg.baseline_count)
        self.last_update: float | None = None
        self.reference: dict[Sensor, Reference] = {}

    @property
    def ready(self) -> bool:
        return len(self.samples) >= self.cfg.learn_count

    def reset(self) -> None:
        """Restart learning without touching the incident lifecycle."""
        self.samples.clear()
        self.reference.clear()
        self.last_update = None

    def eligible(self, features: dict[Sensor, Features]) -> bool:
        for s, (low, high) in zip(Sensor, self.cfg.learn_bands, strict=True):
            x = features[s]
            if not x.usable or x.current.value is None or not low <= x.current.value <= high:
                return False
            if s in self.reference:
                z = self.reference[s].deviation(x.current.value)
                if abs(z) >= self.cfg.reject_z:
                    return False
        return True

    def update(self, features: dict[Sensor, Features], at: float, *, freeze: bool) -> bool:
        if freeze or not self.eligible(features):
            return False
        if self.last_update is not None and at - self.last_update < self.cfg.update_s:
            return False
        self.samples.append(tuple(float(features[s].current.value) for s in Sensor))
        self.last_update = at
        self.rebuild()
        return True

    def rebuild(self) -> None:
        """Derive the same robust statistics after admission or trusted restoration."""
        refs = {}
        for s, column, floor in zip(Sensor, zip(*self.samples), self.cfg.noise_floor, strict=True):
            center = median(column)
            mad = median(abs(v - center) for v in column)
            refs[s] = Reference(center, max(floor, 1.4826 * mad))
        self.reference = refs
