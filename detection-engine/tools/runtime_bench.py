"""Staged accelerated local benchmark. No hardware, network or production data."""
import argparse
from collections import Counter
import json
from math import ceil
from pathlib import Path
import platform
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import psutil

from detection_engine.contract import Source
from detection_engine.corpus import NOTICE, save
from detection_engine.delivery import MockBackend
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.scenarios import Plan, SCENARIOS, samples
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode

SMALL = ("normal", "fire_outage", "saturation")
STAGES = {"smoke": (SMALL, 1), "representative": (SCENARIOS, 1),
          "volume": (SCENARIOS, 12), "endurance": (SMALL + ("fire", "loss"), 36)}
CYCLES = 120
SEED = 35001


class TimedRuntime(Runtime):
    def __init__(self, cfg):
        self.latencies = []
        super().__init__(cfg)

    def process(self, item):
        start = perf_counter()
        result = super().process(item)
        if item.event and item.event.reading:
            self.latencies.append((perf_counter()-start)*1000)
        return result


def workload(names, block):
    # Recur without resetting per-room time, sequence or ownership.
    source = Source("day2c-local", True)
    assignments = tuple((f"B9-F1-R{i+1}", name) for i, name in enumerate(names))
    plan = Plan(assignments, SEED+block, CYCLES)
    for sample in samples(plan):
        at = sample.acquisition_s + block*CYCLES*plan.interval
        if not sample.delivered:
            yield Input(source, at, silent_room=sample.room)
            continue
        fields = sample.raw.split(",")
        fields[2] = str(301 + block*CYCLES + sample.tick)
        event, = decode(source, [",".join(fields).encode("ascii")])
        yield Input(source, at, event)


def sizes(path):
    return {suffix or "main": file.stat().st_size if file.exists() else 0
            for suffix in ("", "-wal", "-shm") for file in [Path(str(path)+suffix)]}


def run(cfg, stage):
    names, blocks = STAGES[stage]
    mock = MockBackend()
    proc = psutil.Process()
    db = cfg.database
    schedule = len(names)*CYCLES*blocks
    started = perf_counter()
    with TimedRuntime(cfg) as rt:
        store = rt.store
        pragma = {p: store.db.execute(f"PRAGMA {p}").fetchone()[0]
                  for p in ("journal_mode", "synchronous", "locking_mode", "busy_timeout")}
        if (rt.health()["effective"] != cfg.mode or pragma["synchronous"] != 2
                or pragma["journal_mode"] != "wal" or pragma["locking_mode"] != "exclusive"):
            raise RuntimeError("incorrect runtime profile")
        initial = sizes(db)
        init = perf_counter()-started
        history = []
        peak = drain_s = 0
        commits_s = 0.
        commit = store.commit

        def timed_commit(*args):
            nonlocal commits_s
            start = perf_counter()
            commit(*args)
            commits_s += perf_counter()-start

        store.commit = timed_commit
        cpu = process_time()
        start = perf_counter()
        for block in range(blocks):
            # Deliberate one- and two-failure bursts across the endurance run.
            if stage == "endurance":
                mock.failures = 1 + block % 2
            rt.consume(workload(names, block))
            peak = max(peak, store.counts()["pending"])
            t = perf_counter()
            for offset in (0, 1, 3):
                store.deliver(mock, now=block*CYCLES*2+offset, budget=10000)
                if not store.counts()["pending"]:
                    break
            drain_s += perf_counter()-t
            history.append(dict(block=block+1, elapsed_s=perf_counter()-start,
                                rss=proc.memory_info().rss, sizes=sizes(db),
                                active=rt.health()["active"], **store.counts()))
        elapsed = perf_counter()-start
        cpu_s = process_time()-cpu
        health = rt.health()
        counters = health["counters"]
        latency = sorted(rt.latencies)
        timing = {str(q): latency[ceil(q*len(latency)/100)-1] for q in (50, 95, 99, 100)}
        before_close = sizes(db)
        rows = store.db.execute("SELECT count(*) FROM rooms").fetchone()[0]
        closing = perf_counter()
    close_s = perf_counter()-closing
    final = sizes(db)
    memory = proc.memory_info()
    # Count unique durable transitions from acknowledged envelopes, including
    # multiple kinds for one transition. No claim of permanent event history.
    events = list(mock.received.values())
    transitions = {e["payload"]["transition_id"] for e in events if e["kind"] != "telemetry"}
    incidents = [e["payload"] for e in events if e["kind"] == "incident"]
    actions = Counter(p["action"] for p in incidents)
    opened = {p["incident_id"] for p in incidents if p["action"] == "open"}
    rejected = sum(counters.get(k, 0) for k in ("invalid", "malformed", "ignored_temporal"))
    delivered = counters["accepted"] + counters.get("invalid", 0) + counters.get("malformed", 0)
    if (health["pending"] or health["dead"] or health["inference_failures"] or rejected
            or rows != len(names) or counters["inputs"] != schedule
            or delivered != len(latency) or len(latency) != counters["processed"]
            or len(events) != counters["envelopes"]
            or len(transitions) != counters["transitions"] or len(opened) != counters["open"]
            or actions["close"] + health["active"] != len(opened)):
        raise RuntimeError("benchmark accounting mismatch")
    with Runtime(cfg) as check:
        if (check.health()["active"] != health["active"] or check.health()["rooms"] != rows
                or check.store.counts() != {"pending": 0, "dead": 0}):
            raise RuntimeError("checkpoint failed reopen")
    return dict(notice=NOTICE, stage=stage, mode=cfg.mode, policy=cfg.review_policy,
                environment=dict(os=platform.platform(), cpu=platform.processor(),
                                 logical_cpus=psutil.cpu_count(), ram=psutil.virtual_memory().total,
                                 python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                                 psutil=psutil.__version__),
                config=dict(names=names, blocks=blocks, ticks=CYCLES, seed=SEED, interval=2,
                            queue=cfg.queue_size, outbox=cfg.outbox_limit, settings=cfg.settings.version,
                            polarity=cfg.settings.polarity, telemetry_every=cfg.telemetry_every,
                            model=cfg.trusted_sha256 if cfg.mode == "hybrid" else None, **pragma),
                scheduled=schedule, delivered=delivered, processed=counters["processed"],
                rejected=rejected,
                simulated_s=blocks*CYCLES*2, init_s=init, elapsed_s=elapsed, cpu_s=cpu_s,
                close_s=close_s, total_s=init+elapsed+close_s, commit_s=commits_s, delivery_s=drain_s,
                processed_per_s=len(latency)/elapsed, process_ms=timing,
                peak_working_set=getattr(memory, "peak_wset", None), rss=memory.rss,
                db_initial=initial, db_before_close=before_close, db_after_close=final,
                db_growth=final["main"]-initial["main"], history=history,
                checkpoints=rows, transitions=len(transitions), incident_ids=len(opened),
                incident_actions=actions, kinds=Counter(e["kind"] for e in events),
                unique_acks=len(events), pending_peak=peak, reopen_verified=True, runtime=health)


def main():
    p = argparse.ArgumentParser(description=NOTICE)
    p.add_argument("stage", choices=STAGES)
    p.add_argument("mode", choices=("rule", "hybrid"))
    p.add_argument("out", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--sha256", default="")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out/f"{args.stage}-{args.mode}.json"
    if target.exists():
        raise FileExistsError(target.name)
    with TemporaryDirectory(dir=args.out) as folder:
        cfg = Config(mode=args.mode, model=args.model, trusted_sha256=args.sha256,
                     settings=Settings(polarity=Polarity.FALLING),
                     database=Path(folder)/"bench.sqlite", telemetry_every=50)
        result = run(cfg, args.stage)
    save(target, result)
    print(NOTICE)
    print(target.name, json.dumps({k: result[k] for k in (
        "scheduled", "delivered", "elapsed_s", "processed_per_s", "commit_s",
        "peak_working_set", "db_growth", "unique_acks", "pending_peak", "process_ms")}))


if __name__ == "__main__":
    main()
