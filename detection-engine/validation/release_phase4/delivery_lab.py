"""Phase 4 cloud demand. Real envelopes/SQLite, synthetic transports, no SDK clients."""
from collections import Counter, deque
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import json
import logging
from pathlib import Path
import random
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
D04 = HERE.parent/"d04"
sys.path.insert(0, str(D04))
from bench import BIND, ROOMS, TICKS, config, item
from common import MODEL, PIN, peak, summary
from detection_engine import quota
from detection_engine.delivery import Ack, MockBackend, envelopes
from detection_engine.outbox_v2 import BURST, retain_sample
from detection_engine.runtime import Input, Runtime
from detection_engine.runtime_status import INTERVAL, STEADY_INTERVAL

SEED = 441770
CAP = quota.DEFAULT
RESERVE = 100
DAY = 86400
CADENCES = (1, 2, 30)


def generated(old):
    """Repeat the D04 controlled trace. Derive telemetry policy decisions per sample."""
    period = old["period_s"]
    missing = old["missing_per_room_each_cycle"]
    counts = Counter()
    samples = Counter()
    states = {}
    schedule = []
    with Runtime(config()) as rt:
        assert rt.advisor.model.pin == PIN
        for n in range(TICKS):
            loss = bool(period and (n-30) % (period//2) < missing)
            safety, selected = [], Counter()
            for i,room in enumerate(ROOMS):
                hot = 80+10*i <= n%450 < 88+10*i
                x = (Input(BIND.source, n*2, silent_room=room) if loss else
                     item(room, n+1, n*2, 64 if hot else None))
                outcome = rt.process(x)
                if not outcome:
                    continue
                snap, advice = outcome
                states[room] = snap.health == "HEALTHY" and snap.severity == "NORMAL"
                reading = x.event.reading if x.event else None
                for every in CADENCES:
                    use = retain_sample(reading, snap, every)
                    if reading and (snap.incident_id or snap.transition or not states[room]):
                        assert use
                    selected[every] += use
                    samples[every] += use
                for msg in envelopes(rt.monitor.rooms[BIND.source,room], snap, reading, advice,
                                     rt.advisor.model.pin, bool(reading)):
                    counts[msg["kind"]] += 1
                    if msg["kind"] != "telemetry":
                        safety.append(msg["kind"])
            healthy = len(states) == 3 and all(states.values())
            schedule.append((safety, tuple(selected[k] for k in CADENCES), healthy))
        opens = rt.counts["open"]
    assert counts["telemetry"] == samples[1]
    assert opens == old["opens"], (period, missing, opens)
    unchanged = dict(counts) == old["documents"]
    # Optimistic, instantaneous ACKs. The disturbance/queue model below adds pressure.
    steady = False
    reports = 0
    last = -INTERVAL
    for t in range(TICKS*2):
        healthy = schedule[t//2][2]
        if t-last >= (STEADY_INTERVAL if steady and healthy else INTERVAL):
            reports += 1
            last,steady = t,healthy
    rows = []
    for every in CADENCES:
        events = dict(counts, telemetry=samples[every])
        rows.append(dict(period_s=period, lost_ticks=missing, telemetry_every=every,
                         d04_total=old["writes"], open=opens, events=events,
                         identical_d04_full_events=unchanged,
                         demand_one_marker=sum(events.values())+reports+1,
                         conservative_15s=sum(events.values())+721, status_steady_model=reports))
    return rows, schedule


def projection(pattern, every, daily_loss_s, seed):
    """30 accelerated days. Integer one-second steps, immediate ACKs except scripted losses."""
    rng = random.Random(seed)
    stats, days = Counter(), {}
    queue = deque()
    priority = 0
    telemetry = 0
    next_report = 0
    last_report = -INTERVAL
    healthy_report = False
    index = CADENCES.index(every)
    streak = 0
    unconfirmed = None
    held = 0
    for day in range(1,31):
        used = 0
        for sec in range(DAY):
            t = (day-1)*DAY+sec
            kinds, selected, healthy = pattern[t//2 % TICKS]
            if t%2 == 0:
                queue.extend(kinds)
                priority += len(kinds)
                telemetry += selected[index]
                stats["offered_transitions"] += len(kinds)
                stats["offered_incidents"] += kinds.count("incident")
                stats["offered_samples"] += selected[index]
                stats["peak_queue"] = max(stats["peak_queue"], priority+telemetry)
            if sec < 120 or sec >= 86280 or 7200 <= sec < 7200+daily_loss_s:
                continue
            if not stats["marker"]:
                stats["marker"] += 1
                used += 1
                stats["document_gets"] += 1
            quiet = healthy and not priority and not telemetry
            if t >= next_report and (not healthy_report or not quiet or t-last_report >= STEADY_INTERVAL):
                next_report = t+INTERVAL
                if used < CAP-RESERVE:
                    stats["status"] += 1
                    used += 1
                    healthy_report = quiet
                    last_report = t
                    # Each status adapter revalidates the marker.
                    stats["document_gets"] += 1
                else:
                    stats["reports_blocked"] += 1
                    healthy_report = False
            if held > t or used >= CAP:
                continue
            for _ in range(3):
                if not (priority or telemetry) or used >= CAP:
                    break
                use_priority = priority and (not telemetry or used >= CAP-RESERVE or streak < BURST)
                if unconfirmed:
                    use_priority = unconfirmed != "telemetry"
                kind = queue[0] if use_priority else "telemetry"
                if kind == "telemetry" and used >= CAP-RESERVE:
                    # The quota-reserve scheduler can still process transitions.
                    if not priority:
                        break
                    kind = queue[0]
                retry = kind == unconfirmed
                used += 1
                stats["event_attempts"] += 1
                if retry:
                    stats["duplicate_gets"] += 1
                    stats["document_gets"] += 1
                    unconfirmed = None
                elif not unconfirmed and rng.randrange(200) == 0:
                    # A committed create loses its reply. Model explicit resume after 30 seconds.
                    stats["lost_replies"] += 1
                    unconfirmed = kind
                    held = t + 30
                    break
                if kind == "telemetry":
                    telemetry -= 1
                    streak = 0
                else:
                    assert queue.popleft() == kind
                    priority -= 1
                    stats["acked_incidents"] += kind == "incident"
                    streak = min(BURST,streak+1)
                stats["event_acks"] += 1
        assert 0 <= used <= CAP
        stats["max_daily"] = max(stats["max_daily"],used)
        stats["reserved"] += used
        if day in (7,30):
            assert stats["event_acks"]+telemetry+priority == stats["offered_samples"]+stats["offered_transitions"]
            assert stats["acked_incidents"]+queue.count("incident") == stats["offered_incidents"]
            assert stats["reserved"] == stats["marker"]+stats["status"]+stats["event_attempts"]
            assert stats["lost_replies"]-stats["duplicate_gets"] == bool(unconfirmed)
            days[day] = dict(stats, outstanding=telemetry+priority, transitions_queued=priority,
                telemetry_queued=telemetry, incidents_queued=queue.count("incident"),
                successful_writes=stats["reserved"]-stats["duplicate_gets"],
                amplification=round(stats["event_attempts"]/max(1,stats["event_acks"]),6))
    return dict(daily_outage_s=daily_loss_s, telemetry_every=every, seed=seed, days=days)


def pacing(folder):
    """Compare the same 13 bursts of three owner polls as the D04 pacing case."""
    class Local(MockBackend):
        binding = BIND

        def send(self, envelope):
            timestamps.append(time.monotonic())
            return super().send(envelope)

    timestamps = []
    cfg = config(folder/"paced.sqlite",mode="rule",limit=256)
    local = Local()
    with Runtime(cfg) as rt:
        for n in range(1,17):
            for room in ROOMS:
                rt.process(item(room,n,n*2))
        worker = rt.start_delivery(lambda:local,budget=100)
        before = rt.health()["outstanding"]
        start = time.monotonic()
        for i in range(13):
            time.sleep(max(0,start+i-time.monotonic()))
            for _ in range(3):
                worker.poll()
        duration = time.monotonic()-start
        acked = worker.completed
        worker.close()
        gaps = [b-a for a,b in zip(timestamps,timestamps[1:])]
        assert min(gaps) >= 1/worker.rate - .001
        assert len(local.received) == len(timestamps)
        assert rt.health()["outstanding"] + worker.completed == before
        return dict(before=before, burst_acks=acked, completed_after_close=worker.completed,
                    rate=worker.rate, acks_per_elapsed_s=round(acked/duration,4),
                    elapsed_s=round(duration,4), starts=len(timestamps), intervals=summary(gaps))


def durable(folder):
    """A small full-rate backlog with actual reservations, an ambiguous ACK and replay."""
    path = folder/"outage.sqlite"
    cfg = replace(config(path,mode="rule",limit=12), protect_telemetry=True, telemetry_every=30)
    sink = MockBackend()
    now = datetime.fromisoformat("2026-12-17T18:00:00+00:00").timestamp()
    clock = SimpleNamespace(time=lambda: now,monotonic=lambda: 0.)
    elapsed = []
    with patch.object(quota,"time",clock):
        ledger = quota.WriteBudget.initialize(folder/"ledger.sqlite","demo-local",limit=30,reserve=6)

        class Metered:
            binding = BIND
            status = "created"
            lost = False

            def send(self, envelope):
                self.status = "created"
                try:
                    ledger.charge(envelope["kind"])
                except quota.BudgetStop as e:
                    self.status = str(e)
                    return Ack(envelope["idempotency_key"],False)
                receipt = sink.send(envelope)
                if not self.lost:
                    self.lost = True
                    self.status = "deadline"
                    return Ack(receipt.key,False)
                return receipt

        meter = Metered()
        with Runtime(cfg) as rt:
            for n in range(1,201):
                for room in ROOMS:
                    start = time.perf_counter_ns()
                    rt.process(item(room,n,n*2,65 if n==200 else None))
                    elapsed.append((time.perf_counter_ns()-start)/1e6)
            before = rt.health()["outstanding"]
            identities = {key for key, in rt.store.db.execute("SELECT id FROM pending")}
            worker = rt.start_delivery(lambda:meter, budget=50, rate=100)
            deadline = time.monotonic()+10
            while not worker.paused:
                assert time.monotonic()<deadline
                worker.poll()
                time.sleep(.001)
            assert worker.paused == "deadline" and rt.health()["outstanding"] == before
        size = path.stat().st_size
        with Runtime(cfg) as rt:
            assert rt.health()["outstanding"] == before and rt.health()["active"] == 3
            worker = rt.start_delivery(lambda:meter,budget=50,rate=100)
            deadline = time.monotonic()+10
            while not (worker.priority_only or worker.paused):
                assert time.monotonic()<deadline
                worker.poll()
                time.sleep(.001)
            reserved = worker.priority_only
            # Offer health transitions from alternating unavailable and hot readings. Pending/deferred evidence survives quota exhaustion.
            for n in range(201,210):
                for room in ROOMS:
                    rt.process(item(room,n,n*2,66 if n%2 else float("nan")))
            deadline = time.monotonic()+10
            while not worker.paused:
                assert time.monotonic()<deadline
                worker.poll()
                time.sleep(.001)
            assert worker.paused == "daily_budget" and sum(ledger.usage().values()) == 30
            stored = {key for key, in rt.store.db.execute("SELECT id FROM pending")}
            assert identities <= stored | sink.received.keys()
            assert not (stored & sink.received.keys()) and rt.health()["active"] == 3
            assert sum(x["kind"]=="incident" for x in sink.received.values())==3
            return dict(usage=ledger.usage(),initial_rows=before,queued_after_cut=len(stored),
                        active=3,received_unique=len(sink.received),confirmed_incidents=3,
                        priority_only=reserved, held=worker.paused,
                        db_bytes_at_cut=size,local_process_ms=summary(elapsed))


def main():
    assert __debug__ and sha256(MODEL.read_bytes()).hexdigest()==PIN and CAP==18000
    logging.disable(logging.CRITICAL)
    t0,cpu = time.perf_counter(),time.process_time()
    out = Path(sys.argv[1])
    out.mkdir(parents=True,exist_ok=True)
    dest = out/"delivery.json"
    if dest.exists():
        raise FileExistsError("choose a new output folder")
    with tempfile.TemporaryDirectory(prefix="fg-delivery-") as tmp:
        durable_result = durable(Path(tmp))
        paced = pacing(Path(tmp))
    old = json.loads((D04/"results/quota_curve.json").read_text())["profiles"]
    profiles, projections = [], []
    for i,baseline in enumerate(old):
        rows, pattern = generated(baseline)
        profiles.extend(rows)
        if i == 0 or baseline["writes"] == max(p["writes"] for p in old):
            for j,(every,loss) in enumerate(((1,60),(30,3600),(30,21600))):
                projections.append(dict(period_s=baseline["period_s"],
                                        **projection(pattern,every,loss,SEED+i*10+j)))
    elapsed = time.perf_counter()-t0
    results = dict(synthetic=True, target=CAP,reserve=RESERVE,profiles=profiles,projections=projections,
                   durable=durable_result,pacing=paced,wall_s=round(elapsed,4),peak_mib=peak(),
                   cpu_s=round(time.process_time()-cpu,4))
    with dest.open("x",encoding="utf8") as handle:
        json.dump(results,handle,allow_nan=False,sort_keys=True,indent=2)
    print({k:v for k,v in results.items() if k not in ("profiles","projections")})


if __name__=="__main__":
    main()
