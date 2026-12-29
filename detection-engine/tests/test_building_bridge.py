"""Offline release checks. All bindings and credentials are fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from detection_engine.building_bridge import routes, projection
from detection_engine.delivery import encode, fingerprint
from detection_engine.fg3_receipts import CommissionedRuntime
from test_restart import config, KEYS, R, wire
from dataclasses import replace
from test_restart import BIND
from detection_engine.runtime import Input
from detection_engine.contract import Event, Kind
from test_restart import reply


PLAN = json.loads((Path(__file__).resolve().parents[2]/"simulation/inventory.example.json").read_bytes())


def test_inventory():
    assert len(routes(encode(PLAN))) == 2
    for change in (dict(push="live"), dict(publication=True), dict(destination="other/asia-south1"),
                   dict(bindings=[]), dict(secret="unused")):
        with pytest.raises(ValueError):
            routes(encode(dict(PLAN, **change)))
    with pytest.raises(ValueError):
        routes('{"push":"dry-run",'+encode(PLAN)[1:])


@pytest.mark.parametrize("field", ["gateway","acquisition_id","demo_id","nodes"])
def test_route_collision(field):
    manifest=deepcopy(PLAN)
    a,b=manifest["bindings"]
    b[field]=a[field]
    with pytest.raises(ValueError):
        routes(encode(manifest))


def test_commissioned_wireless_projection(tmp_path):
    binding=replace(BIND,environment="operational",nodes=BIND.nodes[:1],
                    relay="fg-example-default-rtdb.firebaseio.com",destination=PLAN["destination"])
    cfg=replace(config(tmp_path/"fixture.sqlite"),binding=binding)
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        rt.store.transport="rtdb"
        for n in range(1,5):
            raw=wire(1,n,g=-1)
            def receive(packet,at):
                return rt.process(Input(binding.source,at,Event(Kind.DIAGNOSTIC,"FG3"),raw="DATA3,"+packet.hex()))
            receive(raw,2*n)
            ask,=rt.requests()
            receive(reply(ask,raw),2*n+.02)
        body,seal=rt.store.db.execute("SELECT body,fg3_seal FROM pending WHERE json_extract(body,'$.kind')='telemetry' LIMIT 1").fetchone()
        rt.store._verify_event(body,seal)
        event=json.loads(body)
        receipt=dict(body=body,checksum=fingerprint(body),at=event["at_s"],sample_room=R,acquisition_id=binding.acquisition_id)
        key=event["idempotency_key"]
        view=projection(binding,key,receipt)
        assert view["fields"]["mq2_adc"]["value"] is None and view["fields"]["flame_adc"]["value"]==1850
        event["payload"]["fg3"]["transport"]="usb"
        changed=encode(event)
        with pytest.raises(ValueError):
            projection(binding,key,dict(receipt,body=changed,checksum=fingerprint(changed)))
