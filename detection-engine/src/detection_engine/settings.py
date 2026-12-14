"""Experimental offline settings. All numeric rule choices are synthetic hypotheses."""
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class Sensor(StrEnum):
    TEMP = "temperature_c"
    HUM = "humidity_pct"
    GAS = "mq2_adc"
    OPTICAL = "flame_adc"


class Polarity(StrEnum):
    UNKNOWN = "unknown"
    FALLING = "falling"
    RISING = "rising"


@dataclass(frozen=True)
class Limits:
    support: float
    clear: float
    rise_per_s: float
    min_change: float
    critical: float | None = None

    def __post_init__(self):
        if not all(map(isfinite, (self.support, self.clear, self.rise_per_s, self.min_change))):
            raise ValueError("non-finite rule bound")
        if self.support <= self.clear or min(self.rise_per_s, self.min_change) <= 0:
            raise ValueError("invalid hysteresis or rate")
        if self.critical is not None and not self.support < self.critical < float("inf"):
            raise ValueError("critical must exceed support")


@dataclass(frozen=True)
class Settings:
    version: str = "offline-experimental-1"
    capacity: int = 128
    window_s: float = 20
    window_count: int = 32
    min_samples: int = 4
    stale_s: float = 6
    offline_s: float = 14
    stuck_count: int = 10
    baseline_count: int = 60
    learn_count: int = 16
    update_s: float = 2
    # Same order as Sensor. Units are C, RH percentage points, ADC, ADC.
    noise_floor: tuple[float, ...] = (0.5, 1.0, 20, 35)
    learn_bands: tuple[tuple[float, float], ...] = (
        (10, 35), (10, 80), (10, 580), (1400, 2400))
    reject_z: float = 6
    deviation_z: float = 8
    release_z: float = 4
    persistence: int = 3
    recovery: int = 4
    corroboration: int = 2
    humid_context: float = 85
    polarity: Polarity = Polarity.UNKNOWN
    temperature: Limits = Limits(43, 38, 0.35, 5, 60)
    gas: Limits = Limits(800, 600, 22, 220, 2100)
    optical_falling: Limits = Limits(-1250, -1550, 15, 260)
    optical_rising: Limits = Limits(2550, 2250, 15, 260)

    def __post_init__(self):
        if not self.version or not isinstance(self.polarity, Polarity):
            raise ValueError("specify version and optical policy")
        counts = (self.window_count, self.min_samples, self.capacity, self.stuck_count,
                  self.learn_count, self.baseline_count, self.persistence, self.recovery,
                  self.corroboration)
        if not all(type(n) is int and n >= 1 for n in counts):
            raise ValueError("expected positive integer counts")
        if not 2 <= self.min_samples <= self.window_count or self.stuck_count < 2:
            raise ValueError("invalid feature bounds")
        if not 2 <= self.learn_count <= self.baseline_count or not 2 <= self.corroboration <= 3:
            raise ValueError("invalid learning or fusion bounds")
        if not (0 < self.stale_s < self.offline_s < float("inf")
                and 0 < self.window_s < float("inf") and 0 <= self.update_s < float("inf")
                and 0 < self.release_z < self.reject_z <= self.deviation_z < float("inf")
                and 0 <= self.humid_context <= 100):
            raise ValueError("invalid timing or quality policy")
        if (len(self.noise_floor) != len(Sensor) or len(self.learn_bands) != len(Sensor)
                or not all(0 < v < float("inf") for v in self.noise_floor)
                or not all(isfinite(a) and a < b and isfinite(b) for a, b in self.learn_bands)):
            raise ValueError("invalid baseline constraints")
