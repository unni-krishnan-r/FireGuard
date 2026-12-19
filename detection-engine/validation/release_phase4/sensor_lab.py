"""Independent sensor-domain oracle and temporally ordered FG3 fault challenges."""
from collections import Counter
from itertools import product
from math import inf, isnan, nan
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"restart_phase2"))
from support import KEYS, R, ROOMS, SRC, finish, reply, wire
from detection_engine.contract import Quality
from detection_engine.monitor import Monitor
from detection_engine.proof import Gate, decode_frame
from detection_engine.settings import Polarity, Sensor, Settings

AXES = ((26, 47, 66, nan, inf, -inf, 80.01),
        (55, nan, inf, 100.01, -0.02),
        (310, 980, 2200, -1, -2, 4096, 0, 4095),
        (1850, 1000, 2800, -1, -2, 4096, 0, 4095))
# The independent oracle uses published ranges rather than contract.measure.
RANGES = ((-40,80), (0,100), (0,4095), (0,4095))
SEEDS = (4602401, 4602402)


def quality(i, value):
    if (i < 2 and isnan(value)) or (i >= 2 and value == -1):
        return Quality.UNAVAILABLE
    a,b = RANGES[i]
    return Quality.VALID if a <= value <= b else Quality.INVALID


def signed(gate, monitor, e, seq, values, at, room=R):
    raw = wire(e, seq, room, *values)
    frame = decode_frame("DATA3,"+raw.hex(), SRC, KEYS)
    old = gate.heads.get(room)
    request = gate.receive(frame, at).request
    proof = decode_frame("DATA3,"+reply(request, raw).hex(), SRC, KEYS)
    assert gate.receive(proof, at+.02).kind == "verified"
    if old is None:
        status, gap = "first", 0
    elif e != old.generation:
        status, gap = "verified_restart", 0
    else:
        gap = seq-old.seq-1
        status = "gap" if gap else "next"
    snap = monitor.observe(frame.event, at+.02, verified_order=(status, gap))
    return frame, proof, snap


def grid():
    counts = Counter()
    outcomes = Counter()
    for values in product(*AXES):
        qualities = tuple(quality(i,v) for i,v in enumerate(values))
        faults = sum(q!=Quality.VALID for q in qualities)
        if not faults:
            continue
        t, _, gas, optical = values
        crit = (qualities[0]==Quality.VALID and t>=60 or qualities[2]==Quality.VALID and gas>=2100)
        for polarity, active in product(Polarity, (False,True)):
            case = (values, polarity, active)
            gate, monitor = Gate(KEYS), Monitor(Settings(capacity=3, polarity=polarity))
            first, _, prior = signed(gate, monitor, 1, 1, (66 if active else 26, 53, 310, 1850), 2)
            counts["histories"] += 1
            counts["active_entry" if active else "inactive_entry"] += 1
            counts[f"{faults}_bad_channels"] += 1
            counts["at_least_one_invalid"] += Quality.INVALID in qualities
            counts["at_least_one_missing"] += Quality.UNAVAILABLE in qualities
            expected = ((qualities[0]==Quality.VALID and t>=43) +
                        (qualities[2]==Quality.VALID and 800<=gas<4095) +
                        (qualities[3]==Quality.VALID and 0<optical<4095 and
                         ((polarity==Polarity.FALLING and optical<=1250) or
                          (polarity==Polarity.RISING and optical>=2550))))
            for q in range(2,5):
                frame, proof, snap = signed(gate, monitor, 1, q, values, 2*q)
                assert tuple(v.quality for v in frame.event.reading.measurements)==qualities, case
                assert all((v.value is None)==(v.quality!=Quality.VALID)
                           for v in frame.event.reading.measurements), case
                assert not snap.learned and snap.health=="DEGRADED" and snap.severity!="NORMAL", case
                assert ("INVALID_RECORD" in snap.reasons)==(Quality.INVALID in qualities), case
                assert snap.fusion.critical==crit, case
                assert all(snap.features[s].current.quality==Quality.VALID
                           for s in snap.fusion.contributors), case
                counts["fault_observations"] += 1
                if active:
                    assert snap.incident_id==prior.incident_id and snap.severity=="CRITICAL", case
                elif crit:
                    assert snap.severity=="CRITICAL" and snap.incident_id, case
                    counts["immediate_critical_histories"] += int(q==2)
                if polarity==Polarity.UNKNOWN:
                    assert "OPTICAL_POLARITY_UNKNOWN" in snap.reasons, case
                    assert Sensor.OPTICAL not in snap.fusion.contributors, case
            if not active and not crit:
                target = ("UNKNOWN","WATCH","WARNING","WARNING")[expected]
                assert snap.severity==target,(case, snap.severity, target)
                outcomes[target]+=1
            head = dict(gate.heads)
            assert gate.receive(proof,9).kind=="unmatched_proof"
            assert gate.receive(frame,9).kind=="duplicate"
            assert gate.receive(first,9).kind=="historical"
            assert gate.heads==head
            counts["stale_controls"]+=3
    assert counts["histories"]>=10000
    return dict(counts=counts, inactive_noncritical=outcomes)


def sequence(seed):
    """Fault episodes separated by 0–3 clean samples and perceptible communication loss."""
    rng = random.Random(seed)
    counts = Counter()
    for trial in range(180):
        gate = Gate(KEYS)
        polarity = tuple(Polarity)[trial%3]
        monitor = Monitor(Settings(capacity=3, polarity=polarity))
        room = rng.choice(ROOMS)
        _, _, snap = signed(gate, monitor, 1, 1, (66, 53, 310, 1850), 2, room)
        original = snap.incident_id
        at, e, q = 2, 1, 1
        for cycle in range(8):
            mode = rng.choice(("same","gap","boot","silence"))
            counts[mode]+=1
            if mode=="gap":
                q+=1
            elif mode=="boot":
                e+=1
                q=0
            elif mode=="silence":
                at+=18
                offline = monitor.tick(SRC, room, at)
                assert offline.health=="OFFLINE" and offline.incident_id==original
            channel = rng.randrange(4)
            for j in range(rng.randrange(1,5)):
                at+=2
                q+=1
                values = [26+rng.random(),52+rng.random(),rng.randrange(308,322),rng.randrange(1820,1860)]
                if j==0:
                    values[channel] = rng.choice((inf,nan)) if channel<2 else rng.choice((-1,4096))
                _,_,snap = signed(gate, monitor, e, q, values, at, room)
                assert snap.incident_id==original and snap.severity=="CRITICAL"
                if j==0:
                    assert snap.health=="DEGRADED"
                counts["held_observations"]+=1
        for j in range(1,33):
            vals=(26+j%3/10,52+j%4,310+j%5,1840+j%7)
            _,_,snap=signed(gate,monitor,e,q+j,vals,at+2*j,room)
            if snap.incident_id is None:
                assert polarity!=Polarity.UNKNOWN and snap.transition.action=="close"
                counts["clean_recoveries"]+=1
                break
        else:
            assert polarity==Polarity.UNKNOWN
            counts["unknown_still_held"]+=1
        counts["histories"]+=1
    return counts


def repeated_values():
    """A persistent fault may become observable only after several apparent clean readings."""
    result = {}
    for name in ("obvious_before_recovery", "plausible_until_stuck"):
        gate, monitor = Gate(KEYS), Monitor(Settings(capacity=3, polarity=Polarity.FALLING))
        closed = flagged = None
        for q in range(1,26):
            hot = q==1 or (q<13 and name=="obvious_before_recovery")
            values = (66 if hot else 26+q%4/10,52+q%3,310+q%5,1850)
            _,_,snap=signed(gate, monitor, 1, q, values, q*2)
            if snap.transition and snap.transition.action=="close":
                closed = q
            if "OPTICAL_STUCK" in snap.reasons:
                flagged = flagged or q
                assert snap.health=="DEGRADED" and snap.severity!="NORMAL"
        assert flagged==10
        if name=="obvious_before_recovery":
            assert closed is None
        result[name]=dict(close_q=closed,stuck_flag_q=flagged)
    return result


if __name__=="__main__":
    finish("sensors",dict(grid=grid(),intermittent={seed:sequence(seed) for seed in SEEDS},
                          stuck=repeated_values(), axes=[[str(x) for x in row] for row in AXES]))
