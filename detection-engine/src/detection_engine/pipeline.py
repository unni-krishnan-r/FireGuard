"""Offline replay. Only delivered bytes and virtual time enter analysis."""
from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from enum import Enum
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import TextIO

from .contract import Source
from .monitor import Monitor, Snapshot
from .scenarios import Plan, PROVENANCE, samples
from .settings import Polarity, Settings
from .stream import decode


@dataclass(frozen=True)
class Step:
    at_s: float
    room: str
    delivered: bool
    snapshot: Snapshot | None


def replay(plan: Plan, monitor: Monitor) -> Iterator[Step]:
    # Scenario identity and truth labels never enter thresholds or features.
    source = Source(f"synthetic:{plan.run_id}", True)
    for row in samples(plan):
        if row.delivered:
            event, = decode(source, (row.raw.encode("ascii"),))
            snapshot = monitor.observe(event, row.acquisition_s)
        else:
            snapshot = monitor.tick(source, row.room, row.acquisition_s)
        yield Step(row.acquisition_s, row.room, row.delivered, snapshot)


def retained_bytes(root: object) -> int:
    """Approximate size of the retained Python object graph, not process RSS."""
    visited: set[int] = set()

    def visit(x: object) -> int:
        if id(x) in visited:
            return 0
        visited.add(id(x))
        size = sys.getsizeof(x)
        if isinstance(x, dict):
            size += sum(visit(k) + visit(v) for k, v in x.items())
        elif isinstance(x, (tuple, list, set, deque)):
            size += sum(visit(v) for v in x)
        elif not isinstance(x, Enum):
            if hasattr(x, "__dict__"):
                size += visit(vars(x))
            elif hasattr(x, "__slots__"):
                size += sum(visit(getattr(x, attr)) for attr in x.__slots__)
        return size

    return visit(root)


def execute(plan: Plan, events: TextIO | None = None,
            cfg: Settings | None = None) -> dict:
    # Simulations explicitly specify the response direction they synthesize.
    cfg = cfg or Settings(polarity=Polarity(plan.optical))
    if len(plan.assignments) > cfg.capacity:
        raise ValueError("plan exceeds configured room capacity")
    monitor = Monitor(cfg)
    actions, states, health = Counter(), Counter(), Counter()
    scheduled = delivered = 0
    start = perf_counter()
    for step in replay(plan, monitor):
        scheduled += 1
        delivered += int(step.delivered)
        snap = step.snapshot
        if snap is None:
            continue
        if step.delivered:
            states[snap.severity] += 1
            health[snap.health] += 1
        if snap.transition:
            actions[snap.transition.action] += 1
            if events is not None:
                print(json.dumps(asdict(snap.transition), allow_nan=False), file=events)
    seconds = perf_counter() - start
    return {
        "provenance": PROVENANCE, "run_id": plan.run_id, "config": cfg.version,
        "rooms": len(monitor.rooms), "scheduled": scheduled, "delivered": delivered,
        "processed": states.total(), "severity": dict(states), "health": dict(health),
        "transitions": dict(actions),
        "active_at_end": sum(bool(r.incident) for r in monitor.rooms.values()),
        "elapsed_s": round(seconds, 4), "records_per_s": round(delivered / seconds, 1),
        "monitor_bytes_estimate": retained_bytes(monitor),
        "window_points": sum(len(c.points) for r in monitor.rooms.values()
                             for c in r.window.channels.values()),
        "baseline_rows": sum(len(r.baseline.samples) for r in monitor.rooms.values()),
    }


def run_to_path(plan: Plan, path: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as stream:
        return execute(plan, stream)
