"""Deterministic synthetic schedules. No dependency on detection or its outputs."""
import csv
from dataclasses import asdict, dataclass
import hashlib
import json
from math import isfinite
from pathlib import Path
from random import Random
from collections.abc import Iterator

from .contract import MOD, ROOM

SCENARIOS = (
    "normal", "drift", "cooking", "steam", "gas", "optical", "temperature",
    "fire", "warmup", "unavailable", "stuck", "noise", "saturation", "loss",
    "fire_outage",
)
PROVENANCE = "synthetic-unvalidated-v1"


@dataclass(frozen=True)
class Plan:
    """One independently seeded room per assignment, shared virtual tick clock."""

    assignments: tuple[tuple[str, str], ...]
    seed: int = 42
    cycles: int = 360
    interval: float = 2.0
    start: int = 36
    stop: int = 78
    jitter: float = 0.0
    strength: float = 1.0
    optical: str = "falling"

    def __post_init__(self):
        if not 0 <= self.start < self.stop <= self.cycles:
            raise ValueError("require 0 <= start < stop <= cycles")
        if not 0 <= self.jitter < self.interval or not isfinite(self.interval):
            raise ValueError("require finite interval > jitter >= 0")
        if not 0 < self.strength <= 5 or self.optical not in ("falling", "rising"):
            raise ValueError("invalid synthetic amplitude or optical direction")
        rooms = set()
        for room, scenario in self.assignments:
            if not ROOM.fullmatch(room) or len(room) > 15 or room in rooms:
                raise ValueError("expected distinct compatible room IDs")
            if scenario not in SCENARIOS:
                raise ValueError(f"unknown scenario {scenario}")
            rooms.add(room)
        if not rooms:
            raise ValueError("empty scenario plan")

    @property
    def run_id(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Sample:
    scenario_id: str
    scenario: str
    room: str
    seed: int
    tick: int
    acquisition_s: float
    start_s: float
    stop_s: float
    label: str
    delivered: bool
    raw: str
    provenance: str = PROVENANCE


def _line(room: str, seq: int, label: str, fraction: float, rng: Random, plan: Plan) -> str:
    # Shapes are scripted test stimuli, not sensor calibration curves.
    t = 25 + rng.uniform(-0.25, 0.25)
    h = 54 + rng.uniform(-0.6, 0.6)
    g = 320 + rng.uniform(-10, 10)
    f = 1900 + rng.uniform(-18, 18)
    sign = -1 if plan.optical == "falling" else 1
    a = plan.strength
    ramp = a * min(1.0, 2 * fraction)
    match label:
        case "drift":
            t += 2 * fraction * a
            g += 40 * fraction * a
        case "cooking":
            g += 540 * a
            t += 2 * a
        case "steam":
            h += 36 * a
            t += 1.5 * a
        case "gas":
            g += 1200 * ramp
        case "optical":
            f += sign * 960 * a
        case "temperature":
            t += 28 * ramp
        case "fire" | "fire_outage":
            t += 39 * ramp
            g += 2000 * ramp
            f += sign * 1100 * ramp
            h -= 12 * ramp
        case "stuck":
            g = 333
        case "noise":
            t += rng.uniform(-3, 3) * a
            g += rng.uniform(-250, 250) * a
            f += rng.uniform(-450, 450) * a
        case "saturation":
            g, f = 4095, 0

    temp = f"{max(-40, min(80, t)):.1f}"
    hum = f"{max(0, min(100, h)):.1f}"
    gas = max(0, min(4095, round(g)))
    flame = max(0, min(4095, round(f)))
    if label == "warmup":
        gas = -1
    if label == "unavailable":
        temp = hum = "nan"
        gas = flame = -1
    return f"DATA,{room},{seq},{temp},{hum},{gas},{flame}\n"


def samples(plan: Plan) -> Iterator[Sample]:
    # Bounded timing jitter about each nominal tick, independent of sensor draws.
    clock = Random(f"clock:{plan.seed}")
    rooms = [(room, name, Random(f"{plan.seed}:{room}"), f"{plan.run_id}:{room}")
             for room, name in plan.assignments]
    for tick in range(plan.cycles):
        offset = clock.uniform(0, plan.jitter)
        at = tick * plan.interval + offset
        for room, name, rng, scenario_id in rooms:
            start, stop = plan.start * plan.interval, plan.stop * plan.interval
            if name == "warmup":
                start, stop = 0.0, 600.0
            elif name == "normal":
                start = stop = 0.0
            active = start <= at < stop
            fraction = (at - start) / (stop - start) if active else 0.0
            label = name if active else "normal"
            delivered = not (label == "loss" or (label == "fire_outage" and fraction >= 0.55))
            seq = (tick + (1 if name == "warmup" else 301)) % MOD
            raw = _line(room, seq, label, fraction, rng, plan)
            yield Sample(scenario_id, name, room, plan.seed, tick, at, start, stop,
                         label, delivered, raw)


def export(plan: Plan, directory: Path) -> dict:
    """Export a new dataset, refusing to replace previous output."""
    directory.mkdir(parents=True, exist_ok=False)
    raw_path = directory / "gateway.csv"
    csv_path = directory / "samples.csv"
    json_path = directory / "samples.jsonl"
    delivered = count = 0
    with (raw_path.open("wb") as wire, csv_path.open("w", encoding="utf8", newline="") as csv_file,
          json_path.open("w", encoding="utf8", newline="\n") as json_file):
        writer = csv.DictWriter(csv_file, fieldnames=Sample.__dataclass_fields__, lineterminator="\n")
        writer.writeheader()
        for sample in samples(plan):
            row = asdict(sample)
            writer.writerow(row)
            print(json.dumps(row, allow_nan=False), file=json_file)
            if sample.delivered:
                wire.write(sample.raw.encode("ascii"))
                delivered += 1
            count += 1
    files = {}
    for path in (raw_path, csv_path, json_path):
        with path.open("rb") as data:
            files[path.name] = {"bytes": path.stat().st_size,
                                "sha256": hashlib.file_digest(data, "sha256").hexdigest()}
    manifest = dict(provenance=PROVENANCE, run_id=plan.run_id, plan=asdict(plan),
                    scheduled=count, delivered=delivered, files=files)
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf8", newline="\n")
    return manifest
