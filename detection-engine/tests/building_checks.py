"""Isolated receiver -> durable Firestore -> building routing test."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from detection_engine.building_bridge import synchronize, projection
from detection_engine.building_worker import ProjectionWorker
from detection_engine.hosted import provision, changes
from detection_engine.push import Dispatch
from firebase_admin import exceptions as fb
from queue import Queue
from unittest.mock import Mock
from unittest.mock import patch
from google.api_core.exceptions import ServiceUnavailable
from detection_engine.boot_trial import EmulatorAnchor, Trial
from google.api_core.exceptions import FailedPrecondition
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators
from test_restart import BIND, R, KEYS, config, send, wire
from test_boot_trial import offer, readback, challenge

require_emulators()
base = "environments/synthetic/buildings/lab"
with TemporaryDirectory() as work, FG3EmulatorRuntime(replace(config(Path(work)/"test.sqlite"),outbox_limit=100),KEYS) as rt:
    for n in range(1, 6):
        send(rt, wire(1,n,t=66 if n==4 else 25),2*n)
    with closing(FirestoreEmulator(BIND.source,binding=BIND)) as sdk:
        keys=[]
        clock = [0]
        queue = Path(work)/"jobs.sqlite"
        worker = ProjectionWorker(queue,sdk,now=lambda:clock[0])
        with pytest.raises(ValueError):
            worker.submit(worker.prefix.replace("/synthetic/","/operational/")+"a"*64)
        for body,seal in rt.store.db.execute("SELECT body,fg3_seal FROM pending ORDER BY position"):
            rt.store._verify_event(body,seal)
            msg=json.loads(body)
            assert sdk.send(msg).accepted
            for _ in range(2):
                worker.submit(worker.prefix+msg['idempotency_key'])
            if msg['kind'] in ('telemetry','incident'):
                keys.append(msg['idempotency_key'])
        assert len(keys)>=3
        with pytest.raises(ValueError):
            synchronize(sdk,BIND,keys[0])
        sdk.client.document(base+'/routes/'+R).create(BIND.public())
        with patch("detection_engine.building_worker.synchronize",side_effect=ServiceUnavailable("test")):
            assert worker.poll()=="retry"
        worker.close()
        clock[0]=2
        with closing(ProjectionWorker(queue,sdk,now=lambda:clock[0])) as reopened:
            results = []
            while (outcome := reopened.poll()) != "idle":
                results.append(outcome)
            assert len([v for v in results if v in ("advanced","historical")])==len(keys)
            assert "duplicate" not in results
        key=keys[-1]
        data=sdk.client.document(sdk.scope+'/events/'+key).get().to_dict()
        with pytest.raises(ValueError):
            projection(BIND,key,dict(data,checksum='0'*64))
    with closing(FirestoreEmulator(BIND.source,binding=BIND)) as sdk:
        assert synchronize(sdk,BIND,keys[-1])=='duplicate'
        assert synchronize(sdk,BIND,keys[0])=='historical'
        sample=sdk.client.document(base+'/rooms/'+R).get().to_dict()
        assert sample['node']=='node0' and sample['fields']['temperature_c']['value']==25
        assert len(list(sdk.client.collection(base+'/incidents').stream()))==1
        members = {"user":"occupant","oncall":"officer","other":"owner"}
        assert provision(sdk,members)==len(members)+len(BIND.rooms)-1 and provision(sdk,members)==0
        with pytest.raises(ValueError):
            provision(sdk,{"user":"officer"})
        with closing(ProjectionWorker(queue,sdk)) as watcher:
            notifications = Queue()
            watches = changes(watcher,notifications)
            try:
                assert all(w.is_active for w in watches)
                for _ in range(2):
                    watcher.submit(notifications.get(timeout=10))
                    assert watcher.poll() in ("duplicate","historical")
            finally:
                for watch in watches:
                    watch.unsubscribe()
        incident, = sdk.client.collection(base+'/incidents').stream()
        row = incident.to_dict()
        assert row["severity"]=="CRITICAL"
        for uid in members:
            sdk.client.document(base+'/subscriptions/'+uid).create(dict(fid="c"+(uid*10)[:21],channel="a"*32))
        delivery = Path(work)/"dispatch.sqlite"
        timer = [row["verifiedMs"]/1000+.2]
        provider = Mock()
        provider.send.side_effect=[fb.UnavailableError("fixture"),"ok","ok","ok","ok"]
        def dispatch(tests=None):
            return Dispatch(delivery,sdk,provider,tests=tests,approved=members,now=lambda:timer[0])
        with closing(dispatch()) as out:
            out.queue(incident.id)
            out.queue(incident.id)
            assert out.poll()=="queued"
            assert out.poll()==out.poll()=="accepted"
            assert out.poll()=="idle"
        timer[0]+=3
        with closing(dispatch()) as out:
            out.queue(incident.id)
            assert out.poll()=="accepted" and out.poll()=="idle"
            assert provider.send.call_count==4
            assert all(c.args[1]["mode"]=="live" for c in provider.send.call_args_list)
            sdk.client.document(base+'/incidents/'+incident.id).update({"action":"close"})
            assert out.active(incident.id) is None
        with closing(dispatch({"user":"occupant","oncall":"officer"})) as out:
            out.queue(R+"_"+"c"*24)
            sdk.client.document(base+'/members/oncall').delete()
            assert out.poll()=="accepted" and out.poll()=="unassigned"
            assert out.poll()=="idle" and provider.send.call_args.args[1]["mode"]=="test"
        print("PASS hosted watcher, create-only assignments, retry, replay, revocation, mocked push")
        print('PASS signed FG3, durable building views, missing route, checksum, duplicate and ordering fences')


def mirrored_restart(work):
    single = replace(BIND, nodes=BIND.nodes[:1])
    cfg = replace(config(work/"receiver.sqlite"), binding=single)
    with closing(FirestoreEmulator(single.source,binding=single)) as sdk:
        anchor = EmulatorAnchor(sdk)
        witness = work/"witness.sqlite"
        with FG3EmulatorRuntime(cfg,{R:KEYS[R]}) as rt:
            send(rt,wire(1,1),2)
            trial = Trial(rt,witness,anchor)
            trial.provision_fixture()
        before = witness.read_bytes(), cfg.database.read_bytes()
        with FG3EmulatorRuntime(cfg,{R:KEYS[R]}) as rt:
            trial = Trial(rt,witness,anchor)
            old = anchor.ref.get(timeout=2)
            grant = trial.receive(offer(trial),3)
            with pytest.raises(FailedPrecondition):
                anchor.advance(old.update_time,bytes(16))
            trial.receive(readback(trial,grant),3.2)
            trial.receive(challenge(trial,wire(2,1),4),4.1)
            assert trial.head()[0] == 2
        # Only the temporary synthetic files are restored. The independent witness survives.
        witness.write_bytes(before[0])
        cfg.database.write_bytes(before[1])
        with FG3EmulatorRuntime(cfg,{R:KEYS[R]}) as rt:
            for remote in (anchor,None):
                trial = Trial(rt,witness,remote)
                with pytest.raises(ValueError):
                    trial.receive(offer(trial,boot=4),5)
        print("PASS independent witness, stale writer and coordinated local rollback holds")


with TemporaryDirectory() as work:
    mirrored_restart(Path(work))
