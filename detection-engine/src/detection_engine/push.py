"""One active browser per member/building. Only job IDs, never tokens, survive locally."""
import re
import secrets
import sqlite3
import time

from firebase_admin import auth, messaging, initialize_app, delete_app, exceptions as fb
from google.api_core import exceptions as api

from .building_bridge import require
from .operational import OperationalFirestore, _credentials

ROLES = ("occupant", "officer", "owner")
TTL = 300


class FCM:
    def __init__(self, sdk):
        require(type(sdk) is OperationalFirestore and not sdk.reporting)
        sdk.guard()
        self.sdk = sdk
        plan = sdk.plan
        self.app = initialize_app(_credentials(plan, plan.sender, push=True),
                                  {"projectId": plan.project, "httpTimeout": 8}, name="fireguard-push")

    def eligible(self, uid):
        self.sdk.guard()
        try:
            user = auth.get_user(uid, app=self.app)
        except auth.UserNotFoundError:
            return False
        return (not user.disabled and user.email_verified and
                (user.custom_claims or {}).get("fireguard_buildings") is True
                and any(p.provider_id == "password" for p in user.provider_data))

    def send(self, fid, data, seconds):
        self.sdk.guard()
        request = messaging.Message(fid=fid, data=data, webpush=messaging.WebpushConfig(
            headers={"TTL": str(seconds), "Urgency": "high"}))
        return messaging.send(request, app=self.app)

    def close(self):
        delete_app(self.app)


class Dispatch:
    """Persistent per-recipient outbox. One worker per acquisition, with a bounded retry window."""
    def __init__(self, path, sdk, provider, *, tests=None, approved=None, now=time.time):
        self.sdk, self.provider, self.now = sdk, provider, now
        self.binding = b = sdk.binding
        self.base = f"environments/{b.environment}/buildings/{b.site}"
        self.mode = "test" if tests is not None else "live"
        if tests is not None:
            require(len(tests)==2 and set(tests.values())=={"officer","occupant"})
        if type(sdk) is OperationalFirestore:
            require(type(provider) is FCM and provider.sdk is sdk and approved)
        self.approved = approved
        self.tests = tests
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
            scope TEXT, incident TEXT, uid TEXT, stamp INTEGER, attempts INTEGER, due REAL, state TEXT,
            PRIMARY KEY(scope,incident,uid)) STRICT""")
        self.scope = sdk.client.project + "/" + b.acquisition_id + "/" + self.mode

    def get(self, collection, key):
        self.sdk.guard()
        return self.sdk.client.document(f"{self.base}/{collection}/{key}").get(timeout=3,retry=None).to_dict()

    def verify_installation(self, uid):
        """Only an explicitly approved worker may send an opt-in probe."""
        if self.mode != "live" or not self.approved or uid not in self.approved:
            return
        sub = self.get("subscriptions", uid) or {}
        fid, channel = sub.get("fid",""), sub.get("channel","")
        if (not re.fullmatch(r"[cdef][a-zA-Z0-9_-]{21}",fid) or not re.fullmatch("[a-f0-9]{32}",channel)
                or not 0 <= self.now()-sub["updated"].timestamp() < 60
                or self.approved[uid] not in ROLES
                or (self.get("members",uid) or {}).get("role") != self.approved[uid]
                or self.owns(uid,sub) or not self.provider.eligible(uid)):
            return
        previous = self.get("pushChallenges", uid)
        if previous and self.now()-previous["subscription"]["updated"].timestamp() < 30:
            return
        proof = secrets.token_hex(24)
        self.sdk.guard()
        self.sdk.charge("other")
        self.sdk.client.document(f"{self.base}/pushChallenges/{uid}").set(
            {"subscription":sub,"proof":proof},timeout=3,retry=None)
        # No user, site, room or incident information before proof of receipt.
        self.provider.send(fid,dict(mode="verify",channel=channel,proof=proof),60)

    def owns(self, uid, sub):
        owner = self.get("pushOwners",sub["fid"]) or {}
        return (owner.get("uid")==uid and owner.get("channel")==sub["channel"]
                and sub.get("updated") is not None and owner.get("updated")==sub["updated"])

    def active(self, key):
        if not re.fullmatch(r"B\d+-F\d+-R\d+_[a-f0-9]{24}",key):
            return
        room, incident = key.split("_")
        if room not in self.binding.rooms:
            return
        row = self.get("incidents",key)
        if (row and row["site"] == self.binding.site and row["room"] == room and row["incident"] == incident
                and row["acquisition"] == self.binding.acquisition_id and row["session"] == self.binding.demo_id
                and row["kind"] == "incident" and row["action"] in ("open","escalate")
                and row["severity"] in ("WARNING","CRITICAL")
                and 0 <= self.now()-row["verifiedMs"]/1000 < TTL
                and self.get("routes", room) == self.binding.public()):
            return row

    def queue(self, key):
        self.sdk.guard()
        if self.tests is None:
            row = self.active(key)
            if not row:
                return
            stamp = row["verifiedMs"]
            targets = self.approved or {d.id: d.to_dict().get("role") for d in
                                        self.sdk.client.collection(self.base+"/members").stream(timeout=5)}
        else:
            require(key.startswith(self.binding.rooms[0]+"_") and re.fullmatch("[0-9a-f]{24}",key.split("_")[-1])
                    and key.count("_")==1)
            stamp = int(self.now()*1000)
            targets = self.tests
        with self.db:
            for uid, role in targets.items():
                if role in ROLES and re.fullmatch(r"[\w-]{1,128}",uid):
                    self.db.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,?,?,0,0,'queued')",
                                    (self.scope,key,uid,stamp))

    def deliver(self, key, uid, stamp):
        room, incident = key.split("_")
        role = (self.get("members",uid) or {}).get("role")
        if (role not in ROLES or (self.approved is not None and self.approved.get(uid)!=role)
                or (self.tests is not None and self.tests.get(uid)!=role)):
            return "unassigned"
        subscription = self.get("subscriptions", uid) or {}
        fid, channel = subscription.get("fid",""), subscription.get("channel","")
        if not re.fullmatch(r"[cdef][a-zA-Z0-9_-]{21}",fid) or not re.fullmatch("[a-f0-9]{32}",channel):
            return "disabled"
        if not self.provider.eligible(uid):
            return "ineligible"
        severity = "WARNING"
        if self.tests is None:
            row = self.active(key)
            if not row:
                return "inactive"
            stamp, severity = row["verifiedMs"], row["severity"]
        seconds = int(TTL-(self.now()-stamp/1000))
        if not 0 < seconds <= TTL:
            return "expired"
        if self.mode == "live" and self.binding.environment == "operational":
            if not self.owns(uid,subscription) or self.get("subscriptions",uid)!=subscription:
                return "unconfirmed"
        data = dict(mode=self.mode,site=self.binding.site,room=room,incident=incident,at=str(stamp),
                    severity=severity,channel=channel)
        try:
            self.provider.send(fid,data,seconds)
        except messaging.UnregisteredError:
            # Never invalidate a newer browser that replaced this one during delivery.
            if self.mode=="live" and self.binding.environment=="operational":
                self.sdk.guard()
                ref=self.sdk.client.document(f"{self.base}/subscriptions/{uid}")
                current=ref.get(timeout=3,retry=None)
                if current.to_dict()==subscription:
                    self.sdk.charge("other")
                    try:
                        ref.delete(option=self.sdk.client.write_option(last_update_time=current.update_time),
                                   timeout=3,retry=None)
                    except api.FailedPrecondition:
                        pass
            raise
        return "accepted"

    def poll(self):
        now = self.now()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            job = self.db.execute("""SELECT incident,uid,stamp,attempts FROM deliveries WHERE scope=?
                AND state='queued' AND due<=? ORDER BY due,rowid LIMIT 1""",(self.scope,now)).fetchone()
            if not job:
                return "idle"
            key,uid,stamp,n = job
            args = (self.scope,key,uid)
            self.db.execute("UPDATE deliveries SET attempts=attempts+1,due=? WHERE scope=? AND incident=? AND uid=?",
                            (now+60,*args))
        delay = min(60,2**n)
        try:
            outcome = self.deliver(key,uid,stamp)
        except messaging.UnregisteredError:
            outcome = "unregistered"
        except (messaging.QuotaExceededError,fb.ResourceExhaustedError):
            outcome, delay = "queued", 60
        except (fb.UnavailableError,fb.InternalError,fb.DeadlineExceededError,
                api.ServiceUnavailable,api.DeadlineExceeded,TimeoutError):
            outcome = "queued"
        except fb.InvalidArgumentError:
            outcome = "invalid"
        if outcome=="queued" and n>=7:
            outcome="exhausted"
        with self.db:
            self.db.execute("UPDATE deliveries SET state=?,due=? WHERE scope=? AND incident=? AND uid=?",
                            (outcome,self.now()+delay,*args))
        return outcome

    def close(self):
        self.db.close()
