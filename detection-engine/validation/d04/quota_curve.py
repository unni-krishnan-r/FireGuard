"""Count actual generated envelopes across a controlled outage-frequency sweep."""
from collections import Counter
import json
from pathlib import Path
import sys
from common import ROOMS, start, finish
from bench import SRC, TICKS, config, item
from detection_engine.delivery import envelopes
from detection_engine.quota import DEFAULT
from detection_engine.runtime import Input, Runtime
from detection_engine.runtime_status import INTERVAL


def estimate(period, missing):
    counts=Counter()
    with Runtime(config()) as rt:
        for tick in range(TICKS):
            # Fixed phase 60 s on the 120 s profile to match the durable run.
            loss=bool(period and (tick-30)%(period//2)<missing)
            for i,room in enumerate(ROOMS):
                hot=80+10*i<=tick%450<88+10*i
                x=(Input(SRC,2*tick,silent_room=room) if loss else
                   item(room,tick+1,2*tick,64 if hot else None))
                out=rt.process(x)
                if out:
                    s,advice=out
                    reading=x.event.reading if x.event else None
                    for msg in envelopes(rt.monitor.rooms[SRC,room],s,reading,advice,
                                         rt.advisor.model.pin,bool(reading)):
                        counts[msg["kind"]]+=1
    total=sum(counts.values())+1+TICKS*2//INTERVAL
    return dict(period_s=period,missing_per_room_each_cycle=missing,
                documents=counts,writes=total,margin=DEFAULT-total,opens=rt.counts["open"])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    env=start()
    durable=json.loads((Path(sys.argv[1])/"performance.json").read_text())["profiles"]
    records=[estimate(0,0),estimate(120,4)]
    for key,row in zip(("bound","loss"),records):
        assert row["documents"]==durable[key]["receipts"]
    for period in (120,60,30):
        for missing in (2,3,4):
            if (period,missing)!=(120,4):
                records.append(estimate(period,missing))
    finish(env,"quota_curve.json",dict(profiles=records,cap=DEFAULT,status_period_s=INTERVAL))
