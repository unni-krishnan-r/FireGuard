"""One-time Firebase Auth administrator. No account creation, password or membership mutations."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from firebase_admin import auth, initialize_app, delete_app
import google.auth
from google.oauth2.credentials import Credentials

from .binding import _unique
from .building_bridge import routes, require
from .delivery import encode
from .push import ROLES


def grant(app, binding, members, *, devices=None, witnessed=False):
    """Authenticate existing verified accounts. Never overwrite a conflicting assignment."""
    desired = {}
    for uid,role in members.items():
        require(role in ROLES)
        desired[uid] = {"fireguard_buildings":True}
    if devices is not None:
        require(set(devices)=={"gateway","engine"})
        for role,uid in devices.items():
            require(uid not in desired)
            desired[uid] = dict(fg3_role=role,fg3_room=binding.rooms[0],fg3_acquisition=binding.acquisition_id)
            if witnessed:
                desired[uid]["fg4_enabled"] = True
    updates = []
    for uid,claims in desired.items():
        require(re.fullmatch(r"[\w-]{1,128}",uid))
        user = auth.get_user(uid,app=app)
        require(not user.disabled and user.email_verified and any(
            p.provider_id=="password" for p in user.provider_data))
        prior = user.custom_claims or {}
        if uid in members:
            require(not any(k.startswith(("fg3_","fg4_")) for k in prior))
        else:
            require(set(prior)<=set(claims))
        require(all(k not in prior or encode(prior[k])==encode(v) for k,v in claims.items()))
        if prior != {**prior,**claims}:
            updates.append((uid,prior,{**prior,**claims}))
    for uid,before,after in updates:
        require((auth.get_user(uid,app=app).custom_claims or {})==before)
        auth.set_custom_user_claims(uid,after,app=app)
        require(auth.get_user(uid,app=app).custom_claims==after)
    return len(updates)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--devices",choices=["fg3","fg4"])
    parser.add_argument("--apply",action="store_true")
    args = parser.parse_args()
    def read(name):
        return json.loads((args.directory/name).read_bytes(),object_pairs_hook=_unique)
    inventory = routes((args.directory/"inventory.json").read_text(encoding="utf-8-sig"))
    config = read("commission.json")
    b = inventory[config["binding"]["acquisition_id"]]
    require(config["binding"]==b.public() and config["enabled"] is True)
    members = read("members.json")
    devices = read("device-uids.json") if args.devices else None
    project = b.destination.split("/")[0]
    digest = sha256(encode([b.public(),members,devices,args.devices]).encode()).hexdigest()
    print("Grant review",project,b.site,len(members),args.devices,digest)
    if not args.apply:
        return
    require(os.getenv("FIREGUARD_GRANT_APPROVAL")==project+"/"+digest
            and os.getenv("GOOGLE_CLOUD_PROJECT")==project
            and os.getenv("GCLOUD_PROJECT",project)==project
            and not any(os.getenv(k) for k in ("FIREBASE_AUTH_EMULATOR_HOST","FIREBASE_CONFIG",
                       "FIRESTORE_EMULATOR_HOST","FIREBASE_DATABASE_EMULATOR_HOST","GOOGLE_APPLICATION_CREDENTIALS",
                       "GOOGLE_CLOUD_UNIVERSE_DOMAIN","FIREBASE_TOKEN")))
    credential,target = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    require(type(credential) is Credentials and target==project and credential.universe_domain=="googleapis.com")
    app = initialize_app(credential,{"projectId":project},name="fireguard-grants")
    try:
        print("Updated existing accounts",grant(app,b,members,devices=devices,witnessed=args.devices=="fg4"))
    finally:
        delete_app(app)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Grant hold: "+type(exc).__name__) from None
