"""Exercise candidate physical policy with dummy identities in loopback emulators."""
from contextlib import closing
import json
import os
import secrets
import subprocess

from firebase_admin import auth
from detection_engine.contract import Source
from detection_engine.grants import grant
from types import SimpleNamespace
from pathlib import Path
from detection_engine.delivery import encode, fingerprint
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators


def main():
    require_emulators()
    with closing(FirestoreEmulator(Source("mock-serial:rules", True))) as sdk:
        password = secrets.token_urlsafe(24)
        binding=json.loads(Path("simulation/inventory.example.json").read_bytes())["bindings"][0]
        stream=fingerprint(encode(["fg3-gateway:"+binding["gateway"],False]))[:16]
        sid=binding["demo_id"]
        for name in ("reader", "unverified", "unassigned", "occupant"):
            user = auth.create_user(email=name+"@example.invalid", email_verified=name!="unverified",
                                    password=password, app=sdk.app)
            sdk.client.document(f"environments/operational/buildings/South/members/{user.uid}").set(
                {"role": "unknown"})
            sdk.client.document(f"environments/operational/buildings/North/members/{user.uid}").set(
                {"role": "occupant" if name=="occupant" else "officer"})
            if name=="occupant":
                auth.set_custom_user_claims(user.uid,{"fireguard_buildings":True},app=sdk.app)
                continue
            if name != "unassigned":
                claims = dict(fireguard_reader=True,fireguard_stream=stream,fireguard_session=sid)
                if name=="unverified":
                    claims["fireguard_buildings"]=True
                auth.set_custom_user_claims(user.uid,claims,app=sdk.app)
            if name=="reader":
                scope=SimpleNamespace(rooms=["B1-F1-R1"],acquisition_id="example")
                assert grant(sdk.app,scope,{user.uid:"officer"})==1
                assert grant(sdk.app,scope,{user.uid:"officer"})==0
        for key, action in (("fixture","open"),("closed","close"),("occupant-test","escalate")):
            sdk.client.document("environments/operational/buildings/North/incidents/"+key).create({"action":action})
        subprocess.run(["node", "detection-engine/tests/operational_rules.mjs"], check=True,
                       input=json.dumps([password,stream,sid]), text=True, timeout=25)
        if os.environ.get("FG_BUILDING_BROWSER") == "1":
            sdk.client.document("environments/operational/buildings/North/rooms/B1-F1-R1").create(dict(
                site="North", room="B1-F1-R1", verifiedMs=1000, expiresMs=7000, receipt="a"*64,
                severity="NORMAL", health="DEGRADED", kind="telemetry", node="ESP1", gateway="ESP-M",
                recovery="continuity_guard",fields={
                    "temperature_c":{"quality":"valid","value":24.5},
                    "humidity_pct":{"quality":"invalid","value":None},
                    "mq2_adc":{"quality":"unavailable","value":None},
                    "flame_adc":{"quality":"valid","value":4095}}))
            sdk.client.document("environments/operational/buildings/North/incidents/B1-F1-R1_"+"d"*24).create(dict(
                site="North",room="B1-F1-R1",verifiedMs=1100,receipt="b"*64,incident="d"*24,
                severity="WARNING",kind="incident",action="open"))
            subprocess.run(["node","simulation/browser.mjs","--records"],check=True,
                           input=json.dumps(password),text=True,timeout=75)


if __name__ == "__main__":
    main()
