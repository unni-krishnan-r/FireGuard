"""Independent sensor generator. No call to engine scenario generators, no fitting."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
import logging
from math import nan
from random import Random
import time

from common import ENGINE, MODEL, PIN, ROOMS, SOURCE, digest, finish, peak, start, summary
from detection_engine.advisory import load_verified, vector
from detection_engine.contract import Source
from detection_engine.corpus import read_runs
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode

REPS, WORKERS, TICKS = 240, 3, 112
SEED = 9400000
TRIPLES = (
    ("rapid", "gradual", "gas"),
    ("weak", "normal", "steam"),
    ("missing", "invalid", "transient"),
    ("late", "gap", "drift"),
    ("reverse", "noisy", "gas_rail"),
    ("repeated", "hot_shift", "cooking"),
    ("blackout", "single", "optical_rail"),
)
BENIGN = {"normal", "steam", "transient", "drift", "gas_rail", "cooking", "optical_rail"}
MATCHED = {"rapid", "late", "gap", "missing", "invalid", "reverse", "hot_shift",
           "blackout", "noisy", "single"}
ARMS = ("rule", "ml", "hybrid")
SETTINGS = Settings(capacity=3, polarity=Polarity.FALLING)


def schedule(name, seed, room):
    """Truth = scheduled challenge windows independent of any predicted output."""
    rng = Random(seed)
    temp, rh = rng.uniform(21, 31), rng.uniform(40, 67)
    gas, opt = rng.uniform(190, 460), rng.uniform(1650, 2210)
    amp = rng.uniform(.38, 1.28)
    onset = rng.randint(20, 26)
    windows = [(onset, onset+28)]
    if name == "repeated":
        windows = [(onset, onset+14), (onset+rng.randint(16, 25), onset+42)]
    frames = defaultdict(list)
    for i in range(TICKS):
        u = next((i-a for a,b in windows if a <= i < b), None)
        noise = 5 if name == "noisy" else 1
        t = temp + rng.gauss(0,.28)*noise
        h = rh + rng.gauss(0,.74)*noise
        g = gas + rng.gauss(0,19)*noise
        o = opt + rng.gauss(0,32)*noise
        if name == "hot_shift":
            t += 12
            g += 260
            o += 340
        lag = 0
        if u is not None:
            if name == "blackout" or (name == "gap" and u < 10):
                continue
            if name == "late" and u < 6:
                lag = 9
            if name == "gas":
                g += 2200 * amp * min(1,(u+1)/12)
            elif name == "transient" and u < 2:
                t += 15 * amp
                g += 740 * amp
            elif name == "steam":
                t += 7 * amp
                h += 35
                o -= 300 * amp
            elif name == "drift":
                g += 440 * amp * u/27
                t += 4 * amp * u/27
            elif name == "cooking":
                t += 8 * amp
                g += 650 * amp
                h += 17
            elif name == "gas_rail":
                g = 4095
            elif name == "optical_rail":
                o = 0
            elif name not in BENIGN:
                x = amp * min(1, (u+1)/(28 if name == "gradual" else 5))
                if name == "weak":
                    x *= .28
                t += 32*x
                if name != "single":
                    g += 1500*x
                    o += (920 if name == "reverse" else -920)*x
                if name == "missing":
                    t, h, o = nan, nan, -1
                if name == "invalid":
                    h = 103
        t = t if t != t else min(80, max(-40, t))
        if name != "invalid" and h == h:
            h = min(100, max(0,h))
        g = round(max(0,min(4095,g)))
        o = -1 if name == "missing" and u is not None else round(max(0,min(4095,o)))
        raw = f"DATA,{room},{i+1},{t:.1f},{h:.1f},{g},{o}\n".encode("ascii")
        frames[i+lag].append((i,raw))
    return ([] if name in BENIGN else windows), frames


@dataclass
class Trace:
    family: str
    windows: list
    frames: dict
    flags: dict = field(default_factory=lambda: {a:[] for a in ARMS})
    incident: str | None = None
    opened: dict = field(default_factory=dict)
    closed: list = field(default_factory=list)
    escalations: list = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    bins: dict = field(default_factory=Counter)
    masks: Counter = field(default_factory=Counter)

    def observe(self, room, when, tick, pair, model, do_mask):
        snap, advice = pair
        y = any(a <= tick < b for a,b in self.windows)
        fire = y and self.family != "gas"
        tr = snap.transition
        if tr:
            self.counts["transitions"] += 1
            assert tr.room == room and tr.at_s == when
            if tr.action == "open":
                assert self.incident is None and tr.incident_id not in self.opened
                self.incident = tr.incident_id
                self.opened[self.incident] = when
            elif tr.action == "close":
                assert self.incident and tr.incident_id == self.incident
                self.closed.append(when)
                self.incident = None
            elif tr.action == "escalate":
                assert self.incident and self.incident == tr.incident_id
                self.escalations.append(when-self.opened[self.incident])
        assert self.incident == snap.incident_id
        if not snap.features:
            return  # keep previous decision through silence
        self.counts["rows"] += 1
        self.counts["invalid"] += int("INVALID_RECORD" in snap.reasons)
        self.counts["disagree"] += advice.ml_review != advice.rule_review
        self.counts["extra"] += advice.hybrid_review and not advice.rule_review
        self.counts["fire_rows"] += fire
        self.counts["fire_scored"] += fire and advice.score is not None
        for arm, flag in zip(ARMS,(advice.rule_review,advice.ml_review,advice.hybrid_review)):
            self.flags[arm].append((when, flag))
            cell = ("tp" if flag else "fn") if y else ("fp" if flag else "tn")
            self.counts[arm+"_"+cell] += 1
            self.counts[arm+"_fire_"+("tp" if fire and flag else "fn" if fire else
                                      "fp" if flag else "tn")] += 1
        p = advice.score
        if p is None:
            return
        k = min(9,int(p*10))
        self.bins[k,"n"] += 1
        self.bins[k,"sum"] += p
        self.bins[k,"positive"] += int(fire)
        self.bins[k,"se"] += (p-fire)**2
        if do_mask:
            x = vector(snap)
            assert model.score(x) == p
            for j in range(4):
                z = x.copy()
                z[8*j:8*j+8] = [nan, 1., 0., 0., nan, nan, nan, nan]
                q = model.score(z)
                self.masks[j,"count"] += 1
                self.masks[j,"abs_delta"] += abs(q-p)
                self.masks[j,"flips"] += (q >= model.threshold) != (p >= model.threshold)

    def report(self):
        c = self.counts
        c.update(dict(streams=1, events=len(self.windows), opens=len(self.opened),
                      closes=len(self.closed), active_end=int(bool(self.incident)),
                      negative_streams=int(not self.windows),
                      negative_seconds=2*(TICKS-sum(b-a for a,b in self.windows))))
        delays = {"open_to_escalate_s": self.escalations}
        for arm, flags in self.flags.items():
            rises = [t for k,(t,v) in enumerate(flags) if v and (k==0 or not flags[k-1][1])]
            c[arm+"_negative_alert"] += bool(rises) and not self.windows
            c[arm+"_nuisance"] += sum(not any(2*a<=t<2*b for a,b in self.windows) for t in rises)
            detection, recovery = [], []
            for j,(a,b) in enumerate(self.windows):
                starts = [t for t in rises if 2*a<=t<2*b]
                if starts:
                    detection.append(starts[0]-2*a)
                    c[arm+"_duplicates"] += len(starts)-1
                limit = 2*(self.windows[j+1][0] if j+1<len(self.windows) else TICKS)
                active = [v for t,v in flags if t<2*b]
                if active and active[-1]:
                    clears = [t for t,v in flags if 2*b<=t<limit and not v]
                    if clears:
                        recovery.append(clears[0]-2*b)
                    else:
                        c[arm+"_censored"] += 1
            c[arm+"_matched"] += len(detection)
            delays[arm+"_detection_s"] = detection
            delays[arm+"_clear_s"] = recovery
        return self.family, c, delays, self.bins, self.masks


def block(rep):
    before = time.process_time()
    logging.disable(logging.WARNING)
    src = Source(SOURCE, True)
    output = []
    wire = sha256()
    for group, triple in enumerate(TRIPLES):
        rooms = ROOMS[rep%3:] + ROOMS[:rep%3]
        traces = {}
        for k,(room,name) in enumerate(zip(rooms,triple)):
            seed = SEED + rep*100 + (0 if name in MATCHED else group*3+k+1)
            traces[room] = Trace(name,*schedule(name,seed,room))
        with Runtime(Config(settings=SETTINGS)) as base, Runtime(Config(
                mode="hybrid",settings=SETTINGS,model=MODEL,trusted_sha256=PIN)) as hybrid:
            model = hybrid.advisor.model
            assert model
            for i in range(TICKS):
                for room,tr in traces.items():
                    for n,(acq,raw) in enumerate(tr.frames.get(i,[(i,None)])):
                        now = 2*i+n*.01
                        wire.update(raw or b"tick\n")
                        if raw:
                            event, = decode(src, (raw,))
                            x = Input(src,now,event)
                            tr.counts["delivered"] += 1
                            tr.counts["late"] += int(acq<i)
                        else:
                            x = Input(src,now,silent_room=room)
                        one, two = base.process(x), hybrid.process(x)
                        if one is None:
                            assert two is None
                            if raw:
                                tr.counts["ignored"] += 1
                            continue
                        assert one[0] == two[0] and one[1].rule_review == two[1].rule_review
                        assert not one[1].rule_review or two[1].hybrid_review
                        tr.observe(room,now,i,two,model,i%11==0)
            assert not hybrid.advisor.failures
            ids = [identity for tr in traces.values() for identity in tr.opened]
            assert len(ids) == len(set(ids))
            output.extend(t.report() for t in traces.values())
    return output, wire.digest(), time.process_time()-before, peak()


def fraction(x,y):
    return round(x/y,6) if y else None


def metrics(c,arm,target=""):
    tn,fp,fn,tp = (c[arm+"_"+target+k] for k in ("tn","fp","fn","tp"))
    return dict(tn=tn,fp=fp,fn=fn,tp=tp,precision=fraction(tp,tp+fp),recall=fraction(tp,tp+fn),
                fpr=fraction(fp,fp+tn),fnr=fraction(fn,fn+tp),f1=fraction(2*tp,2*tp+fn+fp))


def aggregate(reps):
    import numpy as np
    totals, timing, bins, masks = defaultdict(Counter),defaultdict(list),Counter(),Counter()
    clusters, wire = [], sha256()
    cpu, rss = 0, 0
    paired = defaultdict(Counter)
    for output, fingerprint, seconds, high in reps:
        wire.update(fingerprint)
        cpu += seconds
        rss = max(high,rss)
        block_counts = Counter()
        ref = output[0][1]
        for name,c,t,b,m in output:
            totals[name].update(c)
            block_counts.update(c)
            for k,v in t.items():
                timing[k].extend(v)
            bins.update(b)
            masks.update(m)
            if name in MATCHED and name!="rapid":
                for arm in ARMS:
                    a = arm+"_matched"
                    paired[name][arm+"_lost"] += ref[a]>c[a]
                    paired[name][arm+"_gained"] += ref[a]<c[a]
        clusters.append(block_counts)
    overall = sum(clusters,Counter())
    # A bootstrap block includes all rooms, shared perturbations and repeated incidents.
    rng = np.random.default_rng(940)
    samples = rng.integers(0,len(clusters),(2000,len(clusters)))
    def resample(key):
        return np.array([c[key] for c in clusters])[samples].sum(axis=1)
    def ci(x):
        return [round(float(v),6) for v in np.quantile(x,[.025,.975])]
    intervals = {}
    for arm in ARMS:
        tn,fp,fn,tp = (resample(arm+"_"+k) for k in ("tn","fp","fn","tp"))
        intervals[arm] = dict(recall=ci(tp/(tp+fn)),fpr=ci(fp/(fp+tn)),
                              f1=ci(2*tp/(2*tp+fp+fn)),precision=ci(tp/(tp+fp)),
                              event_recall=ci(resample(arm+"_matched")/overall["events"]))
    intervals["hybrid_minus_rule_event_recall"] = ci(
        (resample("hybrid_matched")-resample("rule_matched"))/overall["events"])
    cal = [dict(bin=j,n=bins[j,"n"],mean_score=fraction(bins[j,"sum"],bins[j,"n"]),
                fire_fraction=fraction(bins[j,"positive"],bins[j,"n"])) for j in range(10)]
    scored = sum(row["n"] for row in cal)
    return dict(replicates=REPS, workers=WORKERS, triples=TRIPLES,
                ticks_per_stream=TICKS, seed=SEED, bootstrap_seed=940,
                worker_task_cpu_s=round(cpu,3), largest_worker_peak_mib=rss,
                input_sha256_of_block_hashes=wire.hexdigest(), counts=overall,
                by_family=totals, intervals95=intervals, paired_vs_rapid=paired,
                rows_any={a:metrics(overall,a) for a in ARMS},
                rows_fire_only={a:metrics(overall,a,"fire_") for a in ARMS},
                latency_s={k:summary(v) for k,v in timing.items()},
                calibration=dict(bins=cal,n=scored,brier=fraction(sum(bins[j,"se"] for j in range(10)),scored),
                    ece=fraction(sum(abs(bins[j,"sum"]-bins[j,"positive"]) for j in range(10)),scored)),
                masking={s:dict(n=masks[j,"count"],flips=masks[j,"flips"],
                                 mean_abs_delta=fraction(masks[j,"abs_delta"],masks[j,"count"]))
                         for j,s in enumerate(["temperature","humidity","gas","optical"])})


def audit():
    model,meta = load_verified(MODEL,PIN)
    directory = ENGINE/"generated/lab/corpus"
    assert digest(directory/"manifest.json") == meta["dataset_manifest_sha256"]
    seen = defaultdict(set)
    result = {}
    for split in ("train","validation","test"):
        h = digest(directory/(split+".jsonl"))
        if split != "test":
            assert h == meta["corpus_hashes"][split]
        runs = delivered = positive = 0
        for run in read_runs(directory,split):
            for key in ("seed","room","run"):
                assert run[key] not in seen[key]
                seen[key].add(run[key])
            assert run["seed"] < SEED
            runs += 1
            for _,_,ok,y in run["rows"]:
                delivered += ok
                positive += ok*y
        result[split] = dict(runs=runs,delivered=delivered,positive=positive,sha256=h)
    return dict(splits=result,distinct_ids={k:len(v) for k,v in seen.items()},
                cutoff=model.threshold,trees=len(model.trees),trained_seed=meta["seed"])


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    env = start()
    original = audit()
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        result = aggregate(pool.map(block,range(REPS)))
    finish(env, "simulation.json",dict(**result,original=original))
