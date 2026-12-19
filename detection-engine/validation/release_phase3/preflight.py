"""Mock-only contract checks. Never invokes the commissioning entry point."""
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
from unittest.mock import patch, MagicMock
from common import BIND, finish
from detection_engine import operational as op, quota
from detection_engine.delivery import encode
from live_check import authorize, exercise, PROJECT, REGION


class Fake:
    project=PROJECT
    _emulator_host=None

    def __init__(self):
        self.data={}
        self.calls=[]
        self.version=0
        self.lose=False

    def document(self,path):
        def guard(args):
            assert args=={"timeout":2,"retry":None}
        def get(**args):
            guard(args)
            self.calls.append("get")
            return NS(exists=path in self.data,to_dict=lambda:self.data.get(path))
        def create(body,**args):
            guard(args)
            assert path not in self.data
            self.data[path]=dict(body)
            self.version+=1
            self.calls.append("create")
            if self.lose:
                raise TimeoutError
            return NS(update_time=self.version)
        def update(fields,option,**args):
            guard(args)
            assert option==self.version and path.endswith("/runtime/current")
            self.data[path].update(fields)
            self.version+=1
            self.calls.append("update")
            return NS(update_time=self.version)
        return NS(get=get,create=create,update=update)

    def write_option(self,last_update_time):
        return last_update_time

    def close(self):
        pass


def denied(fn):
    try:
        fn()
    except ValueError:
        return 1
    raise AssertionError("unexpected permission")


def trial(tmp):
    binding=replace(BIND,site="commissioning",gateway="commissioning",environment="operational",
        destination=PROJECT+"/"+REGION,nodes=tuple((r,"probe-"+n) for r,n in BIND.nodes))
    raw=encode(binding.public()).encode()
    accounts=[k+"@"+PROJECT+".iam.gserviceaccount.com" for k in ("sender","reporter")]
    approval="probe/"+binding.destination+"/"+binding.demo_id
    args=NS(stage="probe",approve=approval,sender=accounts[0],reporter=accounts[1])
    env=dict(GOOGLE_CLOUD_PROJECT=PROJECT,FIREGUARD_COMMISSION=binding.destination+"/"+binding.demo_id,
        FIREGUARD_APPROVED_SENDER=args.sender,FIREGUARD_APPROVED_REPORTER=args.reporter,
        FIREGUARD_PHASE3_APPROVAL=approval,FIREGUARD_PHASE3_PIN=sha256(raw).hexdigest())
    admin=MagicMock()
    admin.__enter__.return_value.get_database.return_value=NS(
        name=f"projects/{PROJECT}/databases/(default)",location_id=REGION,
        type_=op.Database.DatabaseType.FIRESTORE_NATIVE,
        database_edition=op.Database.DatabaseEdition.STANDARD)
    db=Fake()
    choices=[]
    def mint(plan,principal):
        choices.append(principal)
        return object()
    clock=NS(time=lambda:datetime.fromisoformat("2026-12-17T18:00:00+00:00").timestamp(),monotonic=lambda:2)
    with patch.dict(os.environ,env,clear=True), patch.object(op.google.auth,"default",side_effect=AssertionError), \
        patch.object(op,"_credentials",mint),patch.object(quota,"time",clock), \
        patch.object(op.firestore,"Client",return_value=db), \
        patch.object(op.firestore_admin_v1,"FirestoreAdminClient",return_value=admin):
        ledger=quota.WriteBudget.initialize(tmp/"quota",PROJECT)
        p=op.Commission(binding,PROJECT,REGION,*accounts,ledger,True)
        assert authorize(args,raw)==binding
        refusals=denied(lambda:authorize(args,raw+b" "))
        for key in env:
            with patch.dict(os.environ,{key:"wrong"}):
                refusals+=denied(lambda:(authorize(args,raw),p.validate()))
        assert not choices
        assert exercise(p,"metadata")=="metadata_verified"
        assert choices==accounts and not db.calls and not ledger.usage()
        assert exercise(p,"probe")=="marker_and_unavailable_status_verified"
        assert choices==accounts*2 and ledger.usage()=={"marker":1,"status":2}
        assert len(db.data)==2 and all("/events/" not in k for k in db.data)
        counts=db.calls.copy()
        prior=db.data.copy()
        denied(lambda:exercise(p,"probe"))
        assert prior==db.data and ledger.usage()=={"marker":1,"status":2}
        db.data={}
        db.lose=True
        try:
            exercise(p,"probe")
            raise AssertionError
        except TimeoutError:
            assert len(db.data)==1
        denied(lambda:exercise(p,"probe"))
        assert ledger.usage()=={"marker":2,"status":2}
        return dict(negative_gates=refusals, metadata_documents=0, probe_calls=counts, fake_documents=2,
                    refused_occupied=True, refused_after_lost_ack=True, reservations=ledger.usage(),
                    roles_in_order=(choices==accounts*5),live=False)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-preflight-") as folder:
        finish("preflight",trial(Path(folder)))
