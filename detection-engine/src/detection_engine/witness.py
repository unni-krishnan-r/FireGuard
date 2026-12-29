"""Opt-in bounded FG4 release. Requires an existing commissioned head and independent CAS."""
from hashlib import sha256
import hmac
import json
import sqlite3
from contextlib import closing
import re

from .boot_trial import _Anchor, _Witness, MAX, require
from .delivery import encode
from .fg3_receipts import CommissionedRuntime
from .operational import OperationalFirestore
from .proof import mac


class RemoteAnchor(_Anchor):
    def __init__(self, sdk):
        require(type(sdk) is OperationalFirestore and not sdk.reporting and sdk.binding.relay)
        sdk.guard()
        self.sdk = sdk
        self.ref = sdk.client.document("environments/operational/bootWitness/"+sdk.binding.acquisition_id)


class Witness(_Witness):
    """Bind the approved range, application digests and frozen handoff into every seal."""
    def __init__(self, runtime, path, anchor, release):
        require(type(runtime) is CommissionedRuntime and runtime.store.transport=="rtdb"
                and type(anchor) is RemoteAnchor and anchor.sdk.binding == runtime.cfg.binding)
        require(set(release)=={"binding","first","through","chain","local","roomImage","gatewayImage","peer"}
                and release["binding"]==runtime.cfg.binding.public()
                and all(re.fullmatch("[0-9a-f]{64}",release[k]) for k in ("chain","local","roomImage","gatewayImage"))
                and (release["peer"] is None or re.fullmatch("[0-9a-f]{32}",release["peer"]))
                and type(release["first"]) is type(release["through"]) is int
                and 1 < release["first"] <= release["through"] <= MAX)
        self.release = sha256(encode(release).encode()).digest()
        self.ceiling = release["through"]
        self.initial = release["first"]-1
        self.peer = release["peer"]
        super().__init__(runtime,path,anchor)
        require(self.initial <= self.head()[0] <= self.ceiling and self.head()[1]!=self.peer)

    def seal(self, text):
        return mac(self.key,b"FG4 commissioned witness v1\0"+self.release+self.context+text.encode())

    def enroll(self):
        require(self.head()[0]==self.initial and not self.rt.store.unresolved(self.room))
        self._provision()

    def verify(self):
        require(self.path.is_file() and not self.path.is_symlink())
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            text, seal = db.execute("SELECT body,seal FROM witness WHERE id=1").fetchone()
            require(hmac.compare_digest(seal,self.seal(text)) and json.loads(text)["head"]==self.head())
            self.anchor.check(seal)

    def dispatch(self,state,line,at):
        if line.startswith("DATA3,464734"):
            require(line[6+52*2:6+68*2]!=self.peer)
        answer = super().dispatch(state,line,at)
        require(not any(self.rt.counts[k] for k in ("frame_rejected","fg3_retired","fg3_historical",
                                                    "fg3_unmatched_proof","registration_rejected"))
                and self.rt.coverage.get(self.room) not in ("clock_fault","untrusted","storage_fault","conflict"))
        return answer
