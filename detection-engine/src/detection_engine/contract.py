"""Internal types and Gateway CSV grammar. No wire or backend schema changes."""
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
import math
import re

MOD = 1 << 32
ROOM = re.compile(r"B[0-9]+-F[0-9]+-R[0-9]+")
INTEGER = re.compile(r"-?[0-9]{1,11}")
REAL = re.compile(r"(?:-?[0-9]+\.[0-9]|nan|[+-]?inf(?:inity)?)", re.I | re.ASCII)


class Kind(StrEnum):
    ACCEPTED = "accepted"
    INVALID = "invalid"
    MALFORMED = "malformed"
    DIAGNOSTIC = "diagnostic"
    EMPTY = "empty"
    DISCONNECT = "disconnect"


class Quality(StrEnum):
    VALID = "valid"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"


@dataclass(frozen=True)
class Source:
    name: str
    synthetic: bool


@dataclass(frozen=True)
class Values:
    room: str
    seq: int
    temp: float
    hum: float
    gas: int
    flame: int


@dataclass(frozen=True)
class Measurement:
    value: float | int | None
    quality: Quality


@dataclass(frozen=True)
class Reading:
    source: Source
    received_utc: datetime
    room: str
    seq: int
    temperature_c: Measurement
    humidity_pct: Measurement
    mq2_adc: Measurement
    flame_adc: Measurement
    device_id: str | None = None
    gateway_id: str | None = None
    boot_id: str | None = None
    uptime_ms: int | None = None
    acquired_utc: datetime | None = None

    @property
    def measurements(self) -> tuple[Measurement, ...]:
        return self.temperature_c, self.humidity_pct, self.mq2_adc, self.flame_adc


@dataclass(frozen=True)
class Event:
    kind: Kind
    reason: str = ""
    reading: Reading | None = None
    continuity: str = ""
    gap: int = 0


def parse_line(line: str) -> Values | Event:
    """Parse one already framed ASCII line, without CR or LF."""
    if not line:
        return Event(Kind.EMPTY)
    if not line.startswith("DATA,"):
        if line.strip().startswith("DATA"):
            return Event(Kind.MALFORMED, "prefix")
        return Event(Kind.DIAGNOSTIC)
    fields = line.split(",")
    if len(fields) != 7:
        return Event(Kind.MALFORMED, "field_count")
    _, room, seq, temp, hum, gas, flame = fields
    if not all(INTEGER.fullmatch(x) for x in (seq, gas, flame)):
        return Event(Kind.MALFORMED, "integer")
    if not REAL.fullmatch(temp) or not REAL.fullmatch(hum):
        return Event(Kind.MALFORMED, "decimal")
    if seq.startswith("-"):
        return Event(Kind.INVALID, "sequence")
    return Values(room, int(seq), float(temp), float(hum), int(gas), int(flame))


def measure(value: float | int, low: int, high: int, *, adc: bool = False) -> Measurement:
    if (adc and value == -1) or (not adc and math.isnan(value)):
        return Measurement(None, Quality.UNAVAILABLE)
    if not math.isfinite(value) or not low <= value <= high:
        return Measurement(None, Quality.INVALID)
    return Measurement(value, Quality.VALID)


def validate(v: Values, source: Source, now: datetime) -> Event:
    if not ROOM.fullmatch(v.room) or len(v.room) > 15:
        return Event(Kind.INVALID, "room")
    if not 0 <= v.seq < MOD:
        return Event(Kind.INVALID, "sequence")
    reading = Reading(source, now, v.room, v.seq,
                      measure(v.temp, -40, 80), measure(v.hum, 0, 100),
                      measure(v.gas, 0, 4095, adc=True),
                      measure(v.flame, 0, 4095, adc=True))
    if any(m.quality == Quality.INVALID for m in reading.measurements):
        return Event(Kind.INVALID, "measurement", reading)
    reason = "asymmetric_dht" if math.isnan(v.temp) != math.isnan(v.hum) else ""
    return Event(Kind.ACCEPTED, reason, reading)
