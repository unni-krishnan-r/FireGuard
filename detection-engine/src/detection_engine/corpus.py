"""Split-first synthetic run generator. Nothing in this module reads detector outputs."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from random import Random

from .scenarios import Plan, SCENARIOS, samples

NOTICE = "SYNTHETIC / EXPERIMENTAL / NOT VALIDATED FOR FIRE SAFETY"
SPLITS = ("train", "validation", "test")
POSITIVE = ("fire", "fire_outage")
FORMAT = "synthetic-runs-1"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path: Path, body: dict):
    with path.open("x", encoding="utf8", newline="\n") as f:
        print(json.dumps(body, sort_keys=True, allow_nan=False), file=f)


@dataclass(frozen=True)
class Design:
    seed: int = 731
    repetitions: tuple[int, int, int] = (30, 8, 10)
    cycles: int = 150

    def __post_init__(self):
        if (len(self.repetitions) != 3 or not all(1 <= n <= 80 for n in self.repetitions)
                or not 80 <= self.cycles <= 400):
            raise ValueError("expected three groups of 1..80 repetitions and 80..400 ticks")


def runs(design: Design, split: str):
    group = SPLITS.index(split)
    for rep in range(design.repetitions[group]):
        for index, name in enumerate(SCENARIOS):
            n = rep * len(SCENARIOS) + index
            seed = design.seed * 10000 + group * 2000 + n
            rng = Random(seed)
            room = f"B{group+1}-F1-R{n+1}"
            shift = split == "test" and rep % 2 == 1
            count = design.cycles
            onset = rng.randint(count // 5, count * 2 // 5)
            stop = onset + rng.randint(count // 6, count * 2 // 5)
            dt = rng.uniform(1.6, 2.4)
            intensity = rng.uniform(0.35, 0.8) if shift else rng.uniform(0.55, 1.35)
            plan = Plan(((room, name),), seed, count, dt, onset, stop,
                        rng.uniform(0, 0.7), intensity)
            bias = [rng.uniform(-3, 4), rng.uniform(-9, 10),
                    rng.uniform(-90, 140), rng.uniform(-230, 230)]
            drift = rng.uniform(-1.5, 2.5)
            noise = rng.uniform(1.1, 2.0) if shift else rng.uniform(0.1, 0.9)
            outage = rng.random() < (0.55 if shift else 0.2)
            fault_start = rng.randrange(onset, stop)
            fault_end = fault_start + rng.randint(4, 14)
            missing = rng.choice(["dht", "gas", "optical", None, None])
            # Add overlapping nuisance to both positive and negative runs.
            steam = rng.random() < (0.45 if shift else 0.2)
            rows = []
            for s in samples(plan):
                prefix, rid, seq, temp, hum, gas, opt = s.raw.strip().split(",")
                x = s.tick / count
                t = float(temp) + bias[0] + drift*x + noise*rng.uniform(-1, 1)
                h = float(hum) + bias[1] + noise*rng.uniform(-2, 2)
                if steam and onset <= s.tick < stop:
                    h += 25
                g = int(gas)
                if g not in (0, 4095, -1) and s.label != "stuck":
                    g = min(4095, max(0, round(g + bias[2] + drift*x*18 + noise*rng.uniform(-80, 80))))
                o = int(opt)
                if o not in (0, 4095, -1):
                    o = min(4095, max(0, round(o + bias[3] + noise*rng.uniform(-145, 145))))
                dht = "nan,nan" if temp == "nan" else f"{min(80,t):.1f},{min(100,h):.1f}"
                fault = fault_start <= s.tick < fault_end
                if fault and missing == "dht":
                    dht = "nan,nan"
                elif fault and missing == "gas":
                    g = -1
                elif fault and missing == "optical":
                    o = -1
                wire = f"{prefix},{rid},{seq},{dht},{g},{o}\n"
                delivered = s.delivered and not (fault and outage)
                rows.append([s.acquisition_s, wire, delivered, int(s.label in POSITIVE)])
            yield dict(run=plan.run_id, room=room, seed=seed, split=split, shift=shift,
                       scenario=name, positive=name in POSITIVE, start=onset*dt,
                       stop=stop*dt, duration=count*dt, bias=bias, drift=drift,
                       noise=noise, intensity=intensity, steam=steam, missing=missing,
                       fault_ticks=[fault_start, fault_end], outage=outage, rows=rows,
                       notice=NOTICE)


def generate(directory: Path, design: Design = Design()) -> dict:
    directory.mkdir(parents=True, exist_ok=False)
    result = {"notice": NOTICE, "format": FORMAT, "seed": design.seed,
              "cycles": design.cycles, "repetitions": design.repetitions, "groups": {}}
    for split in SPLITS:
        path = directory / (split + ".jsonl")
        counts = Counter()
        with path.open("x", encoding="utf8", newline="\n") as out:
            for run in runs(design, split):
                print(json.dumps(run, allow_nan=False, separators=(",", ":")), file=out)
                counts["runs"] += 1
                for _, _, delivered, positive in run["rows"]:
                    counts["scheduled"] += 1
                    counts["delivered"] += delivered
                    counts["positive"] += delivered * positive
        result["groups"][split] = dict(counts, sha256=digest(path))
    save(directory / "manifest.json", result)
    return result


def read_runs(directory: Path, split: str):
    if split not in SPLITS:
        raise ValueError("unexpected split")
    meta = json.loads((directory / "manifest.json").read_text(encoding="utf8"))
    path = directory / (split + ".jsonl")
    if meta["format"] != FORMAT or meta["groups"][split]["sha256"] != digest(path):
        raise ValueError("incompatible or corrupted corpus")
    with path.open(encoding="utf8") as f:
        for line in f:
            run = json.loads(line)
            if run["split"] != split:
                raise ValueError("mixed partitions")
            yield run
