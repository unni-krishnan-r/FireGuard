"""H5.1. Disposable signed packets and virtual provider time only."""
from dataclasses import replace
from datetime import datetime,timezone
from email.utils import formatdate
import json
from unittest.mock import Mock
from pathlib import Path
import sys
import pytest

from detection_engine import pilot
from detection_engine.fg3_receipts import CommissionedRuntime,PILOT_INTERVAL,ReceiptDelivery
from detection_engine.delivery import encode,fingerprint
from detection_engine.building_bridge import projection
from detection_engine.quota import quota_day
from test_fg3_commission import exchange
from test_restart import BIND,R,KEYS,config,wire

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    from pilot_start import observe
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("case",["ordered","replay","tamper","changed_boot","disconnected"])
def test_passive_observation(tmp_path,case,capsys):
    from detection_engine.firebase_relay import Relay
    b=fixture(tmp_path/"unused").binding
    relay=Relay(b,"AIza"+"x"*35,"fixture@example.invalid","disposable")
    def reader():
        relay.connection=2
        relay.events.put(("connected",None,0,2))
        relay.events.put(("frame","ignored stale connection",0,1))
        for n in range(1,4):
            sample=wire(2 if n==3 and case=="changed_boot" else 1,
                        1 if n==3 and case=="replay" else n,
                        t=float("nan"),h=float("nan"),g=-1,o=-1)
            if case=="tamper":
                sample=sample[:-1]+bytes([sample[-1]^1])
            if case!="disconnected":
                relay.events.put(("frame","DATA3,"+sample.hex(),0,2))
        relay.stop.wait(3)
    relay.reader=reader
    relay.writer=lambda:pytest.fail("writer started")
    if case=="ordered":
        observe(relay,b,{R:KEYS[R]},1)
        out=capsys.readouterr().out
        assert out.count("Signed uplink")==3 and out.count("unavailable")==12
        assert "unverified" in out and "DATA3" not in out
    else:
        with pytest.raises(ValueError,match={"tamper":"authentication","disconnected":"insufficient"}.get(case,"non-advancing")):
            observe(relay,b,{R:KEYS[R]},.5)
    assert relay.stop.is_set() and relay.outgoing.empty()


def fixture(path):
    b=replace(BIND,environment="operational",nodes=BIND.nodes[:1],
              relay="fg-example-default-rtdb.firebaseio.com",destination="fg-example/asia-south1")
    return replace(config(path),binding=b,outbox_limit=200)


def messages(rt):
    result=[]
    for body,seal in rt.store.db.execute("SELECT body,fg3_seal FROM pending ORDER BY position"):
        rt.store._verify_event(body,seal)
        result.append(json.loads(body))
    return result


def test_wireless_cadence_preserves_proofs_and_immediate_alerts(tmp_path):
    cfg=fixture(tmp_path/"pilot.sqlite")
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        rt.store.pilot=True
        rt.store.transport="rtdb"
        for n in range(1,62):
            exchange(rt,wire(1,n,t=float('nan'),g=-1,o=1800+n),2*n)
        assert rt.gate.heads[R].seq==61 and rt.counts["fg3_verified"]==61
        events=messages(rt)
        readings=[e for e in events if e['kind']=='telemetry']
        assert 6<=len(readings)<=9
        assert readings[0]['payload']['sequence']==1
        assert all(r["payload"]["fg3"]["publication_ms"]==20000 for r in readings)
        assert readings[-1]["payload"]["fields"]["mq2_adc"]["quality"]=="unavailable"
        assert readings[-1]["payload"]["fields"]["flame_adc"]["value"]>1800
        assert all(r["payload"]["fg3"]["stale_ms"]<PILOT_INTERVAL*1000 for r in readings)
        e=readings[-1]
        body=encode(e)
        view=projection(cfg.binding,e["idempotency_key"],dict(body=body,checksum=fingerprint(body),
                        at=e["at_s"],sample_room=R,acquisition_id=cfg.binding.acquisition_id))
        assert view["publicationMs"]==20000 and view["expiresMs"]-view["verifiedMs"]<20000
        exchange(rt,wire(1,62,t=68,g=-1),124)
        additional=messages(rt)[len(events):]
        assert any(m["kind"]=="incident" and m["payload"]["action"] in ("open","escalate") for m in additional)
        assert any(m["kind"]=="telemetry" and m["payload"]["sequence"]==62 for m in additional)
        exchange(rt,wire(1,63,t=68,g=-1),126)
        assert rt.gate.heads[R].seq==63
        stored=messages(rt)
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        assert rt.gate.heads[R].seq==63 and messages(rt)==stored
        rt.store.pilot=True
        rt.store.transport="rtdb"
        exchange(rt,wire(1,64,g=-1),128)
        assert any(m["kind"]=="telemetry" and m["payload"]["sequence"]==64 for m in messages(rt))


@pytest.mark.parametrize("values,quality", [
    (dict(t=float("nan"),h=float("nan"),g=-1,o=-1),"unavailable"),
    (dict(t=81,h=101,g=4100,o=-2),"invalid"),
])
def test_authenticated_health_only_survives_reopen(tmp_path,values,quality):
    cfg=fixture(tmp_path/"health.sqlite")
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        rt.store.pilot=True
        rt.store.transport="rtdb"
        for n in range(1,13):
            exchange(rt,wire(1,n,**values),2*n)
        assert rt.gate.heads[R].seq==12 and rt.counts["fg3_verified"]==12
        events=messages(rt)
        assert not any(e["kind"]=="incident" for e in events)
        readings=[e for e in events if e["kind"]=="telemetry"]
        assert [e["payload"]["sequence"] for e in readings]==[1,11]
        for e in readings:
            body=encode(e)
            view=projection(cfg.binding,e["idempotency_key"],dict(body=body,checksum=fingerprint(body),
                at=e["at_s"],sample_room=R,acquisition_id=cfg.binding.acquisition_id))
            assert view["health"]=="DEGRADED" and view["severity"]=="UNKNOWN"
            assert all(f==dict(quality=quality,value=None) for f in view["fields"].values())
            assert all(s+"_"+quality.upper() in view["faults"] for s in ("TEMP","HUM","GAS","OPTICAL"))
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        assert rt.gate.heads[R].seq==12 and messages(rt)==events
        rt.store.pilot=True
        rt.store.transport="rtdb"
        exchange(rt,wire(1,13,t=24,h=float("nan"),g=-1,o=-1),26)
        latest=[e for e in messages(rt) if e["kind"]=="telemetry"][-1]
        assert latest["payload"]["fields"]["temperature_c"]==dict(quality="valid",value=24)


def test_clock_guards():
    t=datetime(2026,12,28,10,tzinfo=timezone.utc).timestamp()
    date=formatdate(t,usegmt=True)
    assert pilot.verified_day(t+.2,t+.5,date)==quota_day(t)
    for a,b in [(155,155.1),(-155,-154.8),(0,2),(.9,.2)]:
        with pytest.raises(ValueError,match="clock"):
            pilot.verified_day(t+a,t+b,date)
    with pytest.raises(ValueError,match="boundary"):
        pilot.verified_day(t-7200,t-7200+.1,formatdate(t-7200,usegmt=True))


def test_wrong_cloud_never_opens_budget(monkeypatch):
    plan=Mock(project="demo",location="asia-south1")
    http=Mock()
    http.get.return_value.status_code=200
    http.get.return_value.json.return_value={"name":"projects/wrong/databases/(default)"}
    from contextlib import nullcontext
    monkeypatch.setattr(pilot,"AuthorizedSession",lambda _: nullcontext(http))
    monkeypatch.setattr(pilot,"_credentials",lambda *args:None)
    monkeypatch.setattr(pilot,"WriteBudget",lambda *a,**kw:pytest.fail("ledger reopened"))
    with pytest.raises(ValueError,match="metadata"):
        pilot.preflight(plan)


@pytest.mark.parametrize("pilot_enabled,reason,retry",[
    (True,"budget_boundary",True),(False,"budget_boundary",False),(True,"daily_budget",False),
    (True,"budget_clock",False),(True,"permission",False),(True,"deadline",True)])
def test_pilot_retry_does_not_override_other_holds(monkeypatch,pilot_enabled,reason,retry):
    from detection_engine.background import BackgroundDelivery
    monkeypatch.setattr(BackgroundDelivery,"poll",lambda self:None)
    delivery=object.__new__(ReceiptDelivery)
    delivery.store=Mock(pilot=pilot_enabled)
    delivery.completed=0
    delivery.remaining=50
    delivery.paused=reason
    delivery.resume=Mock()
    delivery.poll()
    assert (delivery.retry_at is not None)==retry
    delivery.retry_at=0
    delivery.poll()
    assert delivery.resume.called==retry and delivery.remaining==50
