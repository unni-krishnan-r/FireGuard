"""Frozen Day 02 synthetic streams. No imports from any detector or policy."""
import json
from pathlib import Path
from random import Random

from .corpus import NOTICE, digest, save

DESIGN = {
    "development": (8200000, 20, 4),
    "validation": (8210000, 21, 5),
    "final": (8220000, 22, 10),
    "shift": (8230000, 23, 8),
}
NEGATIVE = ("drift", "cooking", "steam", "temperature", "optical", "gas",
            "gas_rail", "optical_rail", "dual_rail", "stuck", "invalid", "noise",
            "outage", "warmup", "mixed_nuisance")
POSITIVE = ("gradual", "rapid", "recurrent", "active_outage", "onset_outage",
            "hazard_rail", "mixed_hazard", "partial_loss", "startup_hazard")
FAMILIES = NEGATIVE + POSITIVE
TICKS = 160
PROTOCOL = Path(__file__).resolve().parents[2] / "docs/day2-protocol.md"


def pulse(i, start, stop, rise, decay):
    if i < start:
        return 0.
    if i < stop:
        return min(1., (i-start+1)/rise)
    return max(0., 1 - (i-stop+1)/decay)


def scenario(split, index):
    first, building, repetitions = DESIGN[split]
    if not 0 <= index < repetitions * len(FAMILIES):
        raise ValueError("outside reserved block")
    name = FAMILIES[index % len(FAMILIES)]
    seed = first + index
    rng = Random(seed)
    room = f"B{building}-F1-R{index+1}"
    shift = split == "shift"
    cadence = rng.uniform(1.6, 2.5)
    jitter = .55 if shift else .24
    times = [0.]
    for _ in range(TICKS):
        times.append(round(times[-1] + cadence*rng.uniform(1-jitter, 1+jitter), 5))
    start = rng.randint(38, 62)
    if name == "startup_hazard":
        start = rng.randint(2, 9)
    stop = start + rng.randint(28, 47)
    spans = [(start, stop)]
    if name == "recurrent":
        start, stop = rng.randint(26, 33), rng.randint(53, 65)
        spans = [(start, stop), (rng.randint(84, 97), rng.randint(120, 134))]
    events = [[times[a], times[b]] for a, b in spans] if name in POSITIVE else []

    base = [rng.uniform(18, 33), rng.uniform(37, 71), rng.uniform(170, 490),
            rng.uniform(1570, 2220)]
    if shift:
        base = [rng.uniform(15, 37), rng.uniform(31, 81), rng.uniform(120, 690),
                rng.uniform(1310, 2480)]
    drift = rng.uniform(-2, 4)
    strength = rng.uniform(.38, .91) if shift else rng.uniform(.62, 1.23)
    noise = rng.uniform(1.4, 2.8) if shift else rng.uniform(.4, 1.2)
    gains = [strength*rng.uniform(.65, 1.25) for _ in range(3)]
    rise = rng.randint(7, 20)
    if name == "rapid":
        rise = rng.randint(2, 5)
    elif name == "gradual":
        rise = rng.randint(21, 28)
    decay = rng.randint(4, 15)
    lag = rng.randint(0, 5)
    outage = None
    if name == "onset_outage":
        outage = (start-5, start+rng.randint(8, 19))
    elif name in ("active_outage", "outage"):
        outage = (start+16, start+rng.randint(26, 38))
    rail = rng.choice(("gas", "optical", "both"))
    fault = rng.choice(("dht", "gas", "optical"))
    fault_start = start+rng.randint(1, 10)
    fault_stop = fault_start+rng.randint(7, 19)
    warm = rng.randint(14, 31)
    nuisance = rng.uniform(.62, 1.3)
    rows = []
    for i in range(TICKS):
        active = any(a <= i < b for a, b in spans)
        t, h, g, o = base
        scale = noise * (4 if name == "noise" and active else 1)
        t += drift*i/TICKS + rng.gauss(0, .32*scale)
        h += rng.gauss(0, 1.1*scale)
        g += 22*drift*i/TICKS + rng.gauss(0, 42*scale)
        o += rng.gauss(0, 65*scale)
        p = pulse(i, start, stop, rise, decay)*nuisance
        if name == "temperature":
            t += 30*p
        if name == "gas":
            g += 1480*p
        if name == "optical":
            o -= 990*p
        if name in ("mixed_hazard", "mixed_nuisance", "cooking", "steam"):
            q = pulse(i, start-12, stop-6, 8, 11)*nuisance
            if name != "steam":
                g += 590*q
                t += 3.6*q
            if name != "cooking":
                h += 34*q
                o -= 230*q
        if events:
            for a, b in spans:
                heat = pulse(i, a, b, rise, decay)
                t += 36*gains[0]*heat
                h -= 10*strength*heat
                g += 1810*gains[1]*pulse(i, a+lag, b, rise, decay)
                o -= 1040*gains[2]*pulse(i, a+lag//2, b, rise, decay)
        g, o = (min(4095, max(0, round(v))) for v in (g, o))
        dht = f"{min(80, max(-40, t)):.1f},{min(100, max(0, h)):.1f}"
        if active:
            if name in ("gas_rail", "dual_rail") or (name == "hazard_rail" and rail != "optical"):
                g = 4095
            if name in ("optical_rail", "dual_rail") or (name == "hazard_rail" and rail != "gas"):
                o = 0
            if name == "stuck":
                g = round(base[2])
            if name == "invalid" and i % 4 in (0, 1):
                o = 4500 if i % 4 else -1
        if name in ("warmup", "startup_hazard") and i < warm:
            g = -1
        if (name == "partial_loss" or shift) and fault_start <= i < fault_stop:
            if fault == "dht":
                dht = "nan,nan"
            elif fault == "gas":
                g = -1
            else:
                o = -1
        delivered = not (outage and outage[0] <= i < outage[1]) and rng.random() >= (
            .055 if shift else .006)
        wire = f"DATA,{room},{301+i},{dht},{g},{o}\n"
        rows.append([times[i], wire, delivered])
    return dict(notice=NOTICE, run=f"d02b-{seed}", seed=seed, room=room,
                split=split, scenario=name, events=events, duration=times[-1],
                base=base, cadence=cadence, noise=noise, strength=strength, gains=gains,
                rise=rise, decay=decay, lag=lag, drift=drift, nuisance=nuisance,
                outage=outage, rail=rail, fault=fault, fault_ticks=[fault_start, fault_stop],
                warm=warm, stimulus_ticks=spans, rows=rows)


def generate(root):
    root.mkdir(parents=True, exist_ok=False)
    groups = {}
    seen = {key: set() for key in ("seed", "run", "room")}
    for split, (first, building, reps) in DESIGN.items():
        path = root / f"{split}.jsonl"
        members = []
        delivered = events = 0
        with path.open("x", encoding="utf8", newline="\n") as stream:
            for index in range(len(FAMILIES)*reps):
                run = scenario(split, index)
                for key, values in seen.items():
                    if run[key] in values:
                        raise ValueError("overlapping runs")
                    values.add(run[key])
                members.append({k: run[k] for k in (*seen, "scenario")})
                delivered += sum(row[2] for row in run["rows"])
                events += len(run["events"])
                print(json.dumps(run, allow_nan=False, separators=(",", ":")), file=stream)
        groups[split] = dict(sha256=digest(path), first_seed=first, building=building,
                             repetitions=reps, runs=len(members), events=events,
                             scheduled=len(members)*TICKS, delivered=delivered,
                             families=dict.fromkeys(FAMILIES, reps), members=members)
    save(root/"manifest.json", dict(notice=NOTICE, protocol=digest(PROTOCOL),
                                   generator=digest(Path(__file__)), ticks=TICKS, groups=groups))


def read(root, split):
    manifest = json.loads((root/"manifest.json").read_text())
    group = manifest["groups"][split]
    path = root / f"{split}.jsonl"
    if (manifest["protocol"] != digest(PROTOCOL)
            or manifest["generator"] != digest(Path(__file__))
            or digest(path) != group["sha256"]):
        raise ValueError("changed protocol, generator or partition")
    with path.open(encoding="utf8") as stream:
        for line, member in zip(stream, group["members"], strict=True):
            run = json.loads(line)
            if (run["split"] != split or run["notice"] != NOTICE
                    or any(run[k] != v for k, v in member.items())):
                raise ValueError("invalid partition membership")
            yield run
