"""Causal, bounded windows with timestamps in elapsed seconds."""
from collections import deque
from dataclasses import dataclass
from math import sqrt
from statistics import median

from .contract import Measurement, Quality, Reading
from .settings import Sensor, Settings


@dataclass(frozen=True, slots=True)
class Features:
    current: Measurement
    count: int
    age_s: float | None
    stale: bool
    stuck: bool
    saturated: bool
    mean: float | None = None
    median: float | None = None
    dispersion: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    trend: float | None = None
    rate: float | None = None
    change: float | None = None

    @property
    def usable(self) -> bool:
        return (self.current.quality == Quality.VALID and not self.stuck
                and not self.stale and not self.saturated)


class Channel:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.points: deque[tuple[float, float]] = deque(maxlen=cfg.window_count)
        self.repeats = 0
        self.last_valid: float | None = None
        self.first_seen: float | None = None

    def append(self, sensor: Sensor, m: Measurement, at: float) -> Features:
        cfg, points = self.cfg, self.points
        if self.first_seen is None:
            self.first_seen = at
        while points and at - points[0][0] > cfg.window_s:
            points.popleft()
        value = m.value
        saturated = sensor in (Sensor.GAS, Sensor.OPTICAL) and value in (0, 4095)
        if m.quality != Quality.VALID or value is None:
            points.clear()
            self.repeats = 0
        else:
            self.last_valid = at
            self.repeats = min(cfg.stuck_count, self.repeats + 1) if (
                points and points[-1][1] == value) else 1
            if saturated:
                points.clear()
            else:
                points.append((at, value))

        age = at - self.last_valid if self.last_valid is not None else None
        n = len(points)
        silence = age if age is not None else at - self.first_seen
        fields = (m, n, age, silence >= cfg.stale_s,
                  self.repeats >= cfg.stuck_count, saturated)
        if n < cfg.min_samples:
            return Features(*fields)
        # Recenter timestamps before the least-squares fit, including for long runs.
        values = [v for _, v in points]
        mean = sum(values) / n
        mean_t = sum(t - at for t, _ in points) / n
        ss_t = ss_v = cross = 0.0
        for t, v in points:
            dt, dv = t - at - mean_t, v - mean
            ss_t += dt * dt
            ss_v += dv * dv
            cross += dt * dv
        return Features(*fields, mean, median(values), sqrt(ss_v / n),
                        min(values), max(values), cross / ss_t if ss_t else None,
                        (values[-1] - values[-2]) / (at - points[-2][0]),
                        values[-1] - values[0])


class Window:
    def __init__(self, cfg: Settings):
        self.channels = {s: Channel(cfg) for s in Sensor}
        self.last: float | None = None

    def push(self, reading: Reading, at: float) -> dict[Sensor, Features]:
        if self.last is not None and at <= self.last:
            raise ValueError("non-increasing observation time")
        self.last = at
        return {s: self.channels[s].append(s, m, at)
                for s, m in zip(Sensor, reading.measurements, strict=True)}
