"""Experimental evidence rules. Input is a causal feature snapshot, never a label."""
from dataclasses import dataclass
from enum import StrEnum

from .baseline import Baseline
from .contract import Quality
from .features import Features
from .settings import Limits, Polarity, Sensor, Settings


class Severity(StrEnum):
    UNKNOWN = "UNKNOWN"
    NORMAL = "NORMAL"
    WATCH = "WATCH"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class Health(StrEnum):
    STARTUP = "STARTUP"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    STALE = "STALE"
    OFFLINE = "OFFLINE"
    RECOVERING = "RECOVERING"


@dataclass(frozen=True, slots=True)
class Evidence:
    sensor: Sensor
    rule: str
    role: str
    value: float
    threshold: float
    # For optical comparisons, report the comparison direction in raw units.
    comparison: str = ">="


@dataclass(frozen=True, slots=True)
class Fusion:
    evidence: tuple[Evidence, ...]
    contributors: tuple[Sensor, ...]
    reasons: tuple[str, ...]
    critical: bool
    holding: bool


def _channel(sensor: Sensor, x: Features, limits: Limits, direction: int,
             baseline: Baseline, cfg: Settings) -> list[Evidence]:
    value = x.current.value
    if x.current.quality != Quality.VALID or value is None:
        return []
    result = []
    sign = ">=" if direction == 1 else "<="

    def add(rule: str, role: str, observed: float, threshold: float):
        comparison = sign[0] if role == "hold" else sign
        result.append(Evidence(sensor, f"{sensor.name}.{rule}", role, observed,
                               direction * threshold, comparison))

    oriented = direction * value
    if limits.critical is not None and oriented >= limits.critical:
        # Even suspect boundary values are surfaced with degraded health.
        add("CRITICAL", "critical", value, limits.critical)
    if not x.usable:
        return result
    if oriented >= limits.support:
        add("ABS", "support", value, limits.support)
    elif oriented > limits.clear:
        add("HOLD", "hold", value, limits.clear)
    if baseline.ready:
        ref = baseline.reference[sensor]
        delta = direction * (value - ref.center)
        z = direction * ref.deviation(value)
        if z >= cfg.deviation_z and delta >= limits.min_change:
            add("DEVIATION", "support", value,
                direction * ref.center + max(cfg.deviation_z * ref.scale, limits.min_change))
        elif z > cfg.release_z and delta > limits.min_change * cfg.release_z / cfg.deviation_z:
            add("DEVIATION_HOLD", "hold", value, direction * ref.center +
                max(cfg.release_z * ref.scale, limits.min_change * cfg.release_z / cfg.deviation_z))
        elif z <= -cfg.deviation_z and delta <= -limits.min_change:
            threshold = ref.center - direction * max(cfg.deviation_z * ref.scale,
                                                    limits.min_change)
            result.append(Evidence(sensor, f"{sensor.name}.OPPOSITE", "opposite",
                                   value, threshold, "<=" if direction == 1 else ">="))
    if (x.trend is not None and direction * x.trend >= limits.rise_per_s
            and direction * x.change >= limits.min_change):
        add("TREND", "support", x.trend, limits.rise_per_s)
    return result


def fuse(features: dict[Sensor, Features], baseline: Baseline, cfg: Settings) -> Fusion:
    reasons = []
    evidence = []
    for sensor, x in features.items():
        if x.current.quality != Quality.VALID:
            reasons.append(f"{sensor.name}_{x.current.quality.name}")
        for flag in ("stale", "saturated", "stuck"):
            if getattr(x, flag):
                reasons.append(f"{sensor.name}_{flag.upper()}")
    for s, limits in ((Sensor.TEMP, cfg.temperature), (Sensor.GAS, cfg.gas)):
        evidence.extend(_channel(s, features[s], limits, 1, baseline, cfg))
    if cfg.polarity == Polarity.UNKNOWN:
        reasons.append("OPTICAL_POLARITY_UNKNOWN")
    else:
        falling = cfg.polarity == Polarity.FALLING
        evidence.extend(_channel(Sensor.OPTICAL, features[Sensor.OPTICAL],
                                 cfg.optical_falling if falling else cfg.optical_rising,
                                 -1 if falling else 1, baseline, cfg))
    humidity = features[Sensor.HUM]
    if humidity.usable and humidity.current.value >= cfg.humid_context:
        evidence.append(Evidence(Sensor.HUM, "HUM.HIGH", "context",
                                 humidity.current.value, cfg.humid_context))
        reasons.append("HIGH_HUMIDITY_CONTEXT")
    contributors = tuple(dict.fromkeys(e.sensor for e in evidence
                                       if e.role in ("support", "critical")))
    critical = any(e.role == "critical" for e in evidence)
    if critical:
        reasons.append("CRITICAL_OVERRIDE")
        # A rail may indicate a fault or an extreme response. Preserve the
        # override while distinguishing support outside the clipped channel.
        if any(e.role == "critical" and features[e.sensor].saturated for e in evidence):
            independent = any(features[s].usable for s in contributors)
            reasons.append("CRITICAL_RAIL_WITH_SUPPORT" if independent
                           else "CRITICAL_RAIL_NO_USABLE_SUPPORT")
    if len(contributors) >= cfg.corroboration:
        reasons.append("CORROBORATED")
    if contributors and any(e.role == "opposite" for e in evidence):
        reasons.append("CONFLICTING_EVIDENCE")
    if not contributors:
        reasons.append("NO_POSITIVE_EVIDENCE")
    return Fusion(tuple(evidence), contributors, tuple(reasons), critical,
                  any(e.role == "hold" for e in evidence))
