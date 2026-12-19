"""Run the D04 generator and scorers on the current legacy path and on FG3.

The historical CLI remains untouched. Its checkout-specific guard belongs to
the original revision. This separate candidate run pins the input files, forest
and block hash. All state is in memory. No actuator or Firestore calls.
"""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import logging
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1]
D04 = HERE.parent / "d04"
sys.path[:0] = [str(D04), str(ENGINE/"tests"), str(ENGINE/"src")]
import simulation as d04
from common import MODEL, PIN, digest, finish, peak
from detection_engine.advisory import Advisor, load
from detection_engine.contract import parse_line
from detection_engine.monitor import Monitor
from detection_engine.proof import Gate, decode_frame
from test_restart import KEYS, SRC, reply, wire

WORKERS = 2


class VerifiedTrace(d04.Trace):
    """The historical scorer predates a continuation of the same incident after a close."""
    def observe(self, room, when, tick, pair, model, do_mask):
        snap, _ = pair
        continuation = "INCIDENT_CONTINUED" in snap.reasons
        if continuation:
            assert self.incident is None and snap.incident_id in self.opened
            assert snap.transition and snap.transition.action != "open"
            self.incident = snap.incident_id
            self.counts["continuations"] += 1
        super().observe(room, when, tick, pair, model, do_mask)
        if continuation and snap.transition.action == "escalate":
            # A resumption of the old peak is distinct from a true escalation.
            self.escalations.pop()


def verified_block(rep):
    """All available current measurements receive immediate simulated replies."""
    start = time.process_time()
    logging.disable(logging.CRITICAL)
    model = load(MODEL, PIN)
    inputs, output = sha256(), []
    for group, triple in enumerate(d04.TRIPLES):
        monitor, gate, advisor = Monitor(d04.SETTINGS), Gate(KEYS), Advisor(model)
        rooms = d04.ROOMS[rep%3:] + d04.ROOMS[:rep%3]
        traces = {}
        for k,(room,name) in enumerate(zip(rooms, triple)):
            seed = d04.SEED + rep*100 + (0 if name in d04.MATCHED else group*3+k+1)
            traces[room] = VerifiedTrace(name, *d04.schedule(name, seed, room))
        for i in range(d04.TICKS):
            for room, trace in traces.items():
                for n,(acq, raw) in enumerate(trace.frames.get(i, [(i, None)])):
                    now = 2*i+n*.01
                    inputs.update(raw or b"tick\n")
                    if raw is None:
                        snap = monitor.tick(SRC, room, now)
                    else:
                        trace.counts["delivered"] += 1
                        trace.counts["late"] += int(acq<i)
                        values = parse_line(raw.decode("ascii").rstrip("\n"))
                        frame = wire(1, values.seq, values.room, values.temp, values.hum,
                                     values.gas, values.flame)
                        current = decode_frame("DATA3,"+frame.hex(), SRC, KEYS)
                        previous = gate.heads.get(room)
                        verdict = gate.receive(current, now)
                        if not verdict.request:
                            assert acq<i and verdict.kind=="historical", (rep, room, i, acq)
                            trace.counts["ignored"] += 1
                            continue
                        assert acq==i
                        proof = decode_frame("DATA3,"+reply(verdict.request, frame).hex(), SRC, KEYS)
                        assert gate.receive(proof, now).kind=="verified"
                        gap = values.seq - previous.seq - 1 if previous else 0
                        status = "first" if not previous else "gap" if gap else "next"
                        snap = monitor.observe(current.event, now, verified_order=(status, gap))
                        assert snap is not None
                    if snap is not None:
                        advice = advisor.advise((SRC, room), snap)
                        assert not advice.rule_review or advice.hybrid_review
                        trace.observe(room, now, i, (snap, advice), model, False)
        assert not advisor.failures
        output.extend(t.report() for t in traces.values())
    return output, inputs.digest(), time.process_time()-start, peak()


def summarize(pool, block, historical):
    start = time.perf_counter()
    data = d04.aggregate(pool.map(block, range(d04.REPS), chunksize=3))
    assert data["input_sha256_of_block_hashes"] == historical["input_sha256_of_block_hashes"]
    counts = data["counts"]
    for key in ("streams", "rows", "events", "delivered", "ignored"):
        assert counts[key] == historical["counts"][key], key
    keys = ("rows", "events", "rule_matched", "hybrid_matched", "ml_matched",
            "rule_nuisance", "opens", "closes", "active_end")
    out = {k:data[k] for k in ("seed", "replicates", "ticks_per_stream", "bootstrap_seed",
                              "input_sha256_of_block_hashes", "worker_task_cpu_s",
                              "largest_worker_peak_mib", "counts", "intervals95",
                              "rows_any", "rows_fire_only", "latency_s")}
    out["by_family"] = {name:{k:values.get(k,0) for k in keys}
                       for name,values in data["by_family"].items()}
    out["same_row_metrics_as_d04"] = data["rows_any"]==historical["rows_any"]
    out["wall_s"] = round(time.perf_counter()-start,3)
    print(block.__name__, out["wall_s"], data["rows_any"]["rule"], flush=True)
    return out


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions are required")
    env = dict(t0=time.perf_counter(), cpu0=time.process_time(), workers=WORKERS,
               model_sha256=PIN, synthetic=True, instantaneous_simulated_proof=True)
    assert digest(MODEL)==PIN
    for line in (HERE.parent/"restart_phase2/baseline.sha256").read_text().splitlines():
        key, name = line.split("  ",1)
        if "/d04/" in name:
            assert digest(ENGINE.parent/name)==key
    original = json.loads((D04/"results/simulation.json").read_bytes())
    with ProcessPoolExecutor(WORKERS) as pool:
        legacy = summarize(pool, d04.block, original)
        verified = summarize(pool, verified_block, original)
    finish(env, "sensors_classification.json", dict(legacy=legacy, verified=verified))
