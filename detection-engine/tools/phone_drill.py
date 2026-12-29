"""One isolated H5.2 Android drill. Never accepts a project, recipient or live payload from the CLI."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

from firebase_admin import auth, initialize_app, messaging
import google.auth
from google.auth.transport.requests import AuthorizedSession
from google.cloud import firestore
from google.oauth2.credentials import Credentials

from detection_engine.binding import Binding, _unique
from detection_engine.delivery import encode
from detection_engine.push import Dispatch
from phone_logins import PROJECT

SITE = "SIMULATION"
ROOM = "B1-F1-R101"
BASE = "environments/operational/buildings/" + SITE
ROLES = {"occupant", "officer"}


def require(ok):
    if not ok:
        raise ValueError("test configuration hold")


def guard():
    require(os.environ.get("GOOGLE_CLOUD_PROJECT")==PROJECT and
            os.environ.get("GCLOUD_PROJECT",PROJECT)==PROJECT and not any(os.getenv(k) for k in (
                "FIRESTORE_EMULATOR_HOST","FIREBASE_AUTH_EMULATOR_HOST","FIREBASE_CONFIG",
                "GOOGLE_APPLICATION_CREDENTIALS","FIREGUARD_COMMISSION","GOOGLE_CLOUD_UNIVERSE_DOMAIN",
                "FIREGUARD_PUSH_APPROVAL","FIREGUARD_HOST_APPROVAL")))


class TestProject:
    """Only the phone test project, using the operator's ADC. No production SDK or device keys."""
    guard = staticmethod(guard)

    def __init__(self, root):
        guard()
        creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        require(type(creds) is Credentials and project==PROJECT and creds.universe_domain=="googleapis.com")
        creds = creds.with_quota_project(PROJECT)
        with AuthorizedSession(creds) as http:
            http.trust_env = False
            result = http.get(f"https://cloudbilling.googleapis.com/v1/projects/{PROJECT}/billingInfo",
                              timeout=10,allow_redirects=False)
            require(result.status_code==200 and result.json().get("billingEnabled") is False)
        def read(name):
            return json.loads((root/name).read_bytes(),object_pairs_hook=_unique)
        self.binding = Binding.parse(encode(read("inventory.json")["bindings"][0]))
        require(self.binding.site==SITE and self.binding.rooms==(ROOM,) and
                self.binding.destination==PROJECT+"/asia-south1" and self.binding.gateway=="test-gateway")
        self.members = read("members.json")
        require(len(self.members)==2 and set(self.members.values())==ROLES)
        self.app = initialize_app(creds,{"projectId":PROJECT,"httpTimeout":10},name="isolated-phone-test")
        self.client = firestore.Client(project=PROJECT,credentials=creds)
        require(self.client.project==self.app.project_id==PROJECT)
        for uid in self.members:
            require(self.eligible(uid))

    def eligible(self, uid):
        guard()
        role = self.members[uid]
        account = auth.get_user(uid,app=self.app)
        return (account.email==role+"@example.invalid" and account.email_verified and not account.disabled
                and account.custom_claims=={"fireguard_buildings":True}
                and self.client.document(BASE+"/members/"+uid).get().to_dict()=={"role":role})

    def subscriptions(self):
        fids = set()
        for uid,role in self.members.items():
            sub = self.client.document(BASE+"/subscriptions/"+uid).get().to_dict() or {}
            valid = bool(re.fullmatch("[cdef][a-zA-Z0-9_-]{21}",sub.get("fid","")) and
                         re.fullmatch("[a-f0-9]{32}",sub.get("channel","")))
            print(role, "registered" if valid else "not registered",flush=True)
            if valid:
                fids.add(sub["fid"])
        return fids

    def send(self, fid, data, seconds):
        guard()
        require(data["mode"]=="test" and data["site"]==SITE and data["room"]==ROOM and
                data["incident"]==self.incident and data["severity"]=="WARNING" and
                len(self.targets)==2 and fid in self.targets and 0 < seconds <= 300)
        current = self.client.document(BASE+"/incidents/"+ROOM+"_"+self.incident).get().to_dict()
        require(current and current.get("simulation") is True and current.get("action")=="open"
                and current.get("severity")=="WARNING" and current.get("room")==ROOM
                and current.get("site")==SITE and current.get("incident")==self.incident)
        message = messaging.Message(fid=fid,data=data,webpush=messaging.WebpushConfig(
            headers={"TTL":str(seconds),"Urgency":"high"}))
        messaging.send(message,app=self.app)


def run(action, incident):
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"/PROJECT
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT",PROJECT)
    project = TestProject(root)
    targets = project.subscriptions()
    if not incident:
        require(action=="status")
        return
    require(re.fullmatch("[0-9a-f]{24}",incident))
    key = ROOM+"_"+incident
    project.incident, project.targets = incident, targets
    db = project.client
    ref = db.document(BASE+"/incidents/"+key)
    current_snapshot = ref.get()
    current = current_snapshot.to_dict()
    if current:
        require(current.get("simulation") is True and current["incident"]==incident and current["site"]==SITE)
    if action=="status":
        print("Simulation", current and current["action"])
        for uid,role in project.members.items():
            print(role,"personal receipt",db.document(BASE+"/members/"+uid+"/receipts/"+key).get().exists)
        print("Responder acknowledgement",db.document(BASE+"/acknowledgements/"+key).get().exists)
        return
    if action=="send":
        require(sys.stdin.isatty() and len(targets)==2 and current and current["action"]=="open")
        require(input(f"Type SEND SIMULATION {incident} to notify only the test occupant and officer: ")
                =="SEND SIMULATION "+incident)
        with closing(Dispatch(root/("drill-"+incident+".sqlite"),project,project,
                              tests=project.members,approved=project.members)) as out:
            out.queue(key)
            for _ in range(2):
                print("FCM test",out.poll(),flush=True)
            states=out.db.execute("SELECT state,count(*) FROM deliveries WHERE scope=? AND incident=? GROUP BY state",
                                  (out.scope,key)).fetchall()
            print("Provider results",states)
            require(states==[("accepted",2)])
        return
    if action=="open":
        require(current is None)
    elif action=="escalate":
        require(current and current["action"]=="open")
    else:
        require(action=="close" and current and current["action"] in ("open","escalate"))
    stamp=int(time.time()*1000)
    severity={"open":"WARNING","escalate":"CRITICAL","close":"UNKNOWN"}[action]
    base=dict(site=SITE,room=ROOM,simulation=True,verifiedMs=stamp,severity=severity,
              receipt=hashlib.sha256(encode([PROJECT,incident,action,stamp]).encode()).hexdigest())
    row=dict(base,kind="incident",action=action,incident=incident)
    fields={k:{"quality":"unavailable","value":None} for k in
            ("temperature_c","humidity_pct","mq2_adc","flame_adc")}
    batch=db.batch()
    if current is None:
        batch.create(ref,row)
    else:
        batch.update(ref,row,option=db.write_option(last_update_time=current_snapshot.update_time))
    batch.set(db.document(BASE+"/rooms/"+ROOM),dict(base,kind="telemetry",health="SIMULATION",
              expiresMs=stamp+6000,fields=fields,node="Test node",gateway="Test gateway"))
    batch.commit()
    print("SIMULATION",action,severity,incident)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("action",choices=["status","open","send","escalate","close"])
    parser.add_argument("incident",nargs="?")
    args=parser.parse_args()
    try:
        run(args.action,args.incident)
    except Exception as exc:
        sys.exit("Phone test held: "+type(exc).__name__)
