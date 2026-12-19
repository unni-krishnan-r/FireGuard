"""One nested accelerated week of real authenticated monitor paths and separate cost models."""
from collections import Counter
import time
from common import KEYS, ROOMS, SRC, finish, peak, reply, wire
from detection_engine.monitor import Monitor
from detection_engine.proof import Gate, decode_frame
from detection_engine.settings import Polarity, Settings

def decode(x):
    return decode_frame("DATA3," + x.hex(), SRC, KEYS)

def simulate():
    monitor = Monitor(Settings(polarity=Polarity.FALLING, capacity=3))
    gate = Gate(KEYS, session=1)
    c = Counter()
    lat = []
    snapshots = {}
    # Full rate and every 30th sample, assumed permitted future export. Daily PT, no DST change.
    loads = {n:Counter() for n in (1, 30)}
    active = {}
    for step in range(1, 302401):
        now = step * 2
        day_s = now % 86400
        seq = (step-1)%10800+1
        epoch = (step-1)//10800+1
        extra = 0
        for i, room in enumerate(ROOMS):
            start = time.perf_counter_ns()
            phase = (step-1-i*100)%1800
            hot = phase in (0, 1, 2)
            missing = phase == 4
            raw = wire(epoch,seq,room,t=66 if hot else 26+step%4*.1,
                       h=105 if phase==1 else 52+step%3,
                       g=-1 if missing else 300+step%7,o=1840+step%8)
            sample = decode(raw)
            old = gate.heads.get(room)
            ask = gate.receive(sample,now)
            answer = gate.receive(decode(reply(ask.request,raw)),now+.02)
            assert answer.kind=="verified" and answer.sample==sample
            order = "first" if not old else "verified_restart" if seq==1 else "next"
            snap = monitor.observe(sample.event,now+.02,verified_order=(order,0))
            assert snap
            c["verified"] += 1
            c["generation_changes"] += order=="verified_restart"
            if hot:
                c["hot"] += 1
                assert snap.severity=="CRITICAL" and snap.incident_id
                if phase:
                    assert active[room]==snap.incident_id
                else:
                    assert room not in active
                    active[room] = snap.incident_id
            if missing:
                assert snap.incident_id==active[room]
                c["missing_held"]+=1
            t = snap.transition
            if t:
                c[t.action]+=1
                extra += int(t.action in ("open","close","escalate")) + (t.previous!=t.severity) + (t.previous_health!=t.health)
                if t.action=="close":
                    assert not hot and phase >= 8 and active.pop(room)
            if step%101==0:
                lat.append(time.perf_counter_ns()-start)
        c["other_envelopes"]+=extra
        for every, load in loads.items():
            added = extra + 3*(seq%every==0)
            load["offline"]+=added
            load["regular"]+=added-extra
            load["priority"]+=extra
            load["max_backlog"]=max(load["max_backlog"], load["regular"]+load["priority"])
            # Unavailable 02:00-08:00, assume explicit resume and optimistic 3/s idle poller.
            if 7200<=day_s<28800 or not 120<=day_s<86280:
                continue
            if not load["marker"]:
                load["marker"]=1
                load["today"]+=1
            if now//15 != (now-2)//15:
                if load["today"]<17900:
                    load["status"]+=1
                    load["today"]+=1
                else:
                    load["status_blocked"]+=1
            capacity=6
            for lane,cap in (("priority",18000),("regular",17900)):
                take=min(capacity,load[lane],max(0,cap-load["today"]))
                load[lane]-=take
                load["delivered"]+=take
                load["today"]+=take
                capacity-=take
            load["max_daily"]=max(load["today"],load["max_daily"])
            assert load["today"]<=18000
        if not day_s:
            for v in loads.values():
                assert v["offline"]==v["delivered"]+v["regular"]+v["priority"]
                v["today"]=0
            hours=now//3600
            if hours in (24,72,168):
                ordered=sorted(lat)
                snapshots[hours]=dict(counts=dict(c),active=len(active),peak_mib=peak(),
                    lat_us={str(q):round(ordered[int(q*len(lat))]/1000,2) for q in (.5,.95,.99)},
                    timed=len(lat), projections={k:dict(v) for k,v in loads.items()})
                print(hours, c,flush=True)
    assert c["verified"]==907200 and c["hot"]==1512 and c["close"]==c["open"]==504
    return snapshots

if __name__=="__main__":
    finish("duration",dict(hours=simulate(), cadence_s=2, simultaneous_boot_interval_h=6,
                           methodology="Gate+Monitor, no SQL. Separate queue/attempt projections, perfect ACKs."))
