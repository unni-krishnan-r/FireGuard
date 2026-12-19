"""Conservative recovery blockers for authenticated observations.

These are diagnostics. They neither infer polarity nor generate positive evidence.
"""
from .contract import Quality
from .features import Features
from .fusion import Fusion
from .settings import Polarity, Sensor, Settings


def assess(features: dict[Sensor, Features], result: Fusion, cfg: Settings) -> tuple[str, ...]:
    """Describe blocked recovery independently of the observed peak severity."""
    reasons = []
    for sensor, x in features.items():
        if x.current.quality != Quality.VALID:
            reasons.append(f"{sensor.name}_{x.current.quality.name}")
        for flag in ("stale", "saturated", "stuck"):
            if getattr(x, flag):
                reasons.append(f"{sensor.name}_{flag.upper()}")
    optical = features[Sensor.OPTICAL]
    if cfg.polarity == Polarity.UNKNOWN:
        reasons.append("OPTICAL_POLARITY_UNKNOWN")
    elif optical.usable and any(s in (Sensor.GAS, Sensor.TEMP) for s in result.contributors):
        # A lone high or low ADC value cannot establish physical response direction.
        # Only raise a conflict alongside independent positive hazard evidence.
        value = optical.current.value
        opposite = (value >= cfg.optical_rising.support if cfg.polarity == Polarity.FALLING
                    else -value >= cfg.optical_falling.support)
        if opposite or any(e.sensor == Sensor.OPTICAL and e.role == "opposite"
                           for e in result.evidence):
            reasons.append("OPTICAL_DIRECTION_CONFLICT")
    return tuple(reasons)
