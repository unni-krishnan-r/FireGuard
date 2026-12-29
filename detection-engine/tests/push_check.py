"""Loopback only. Exchange synthetic provider messages with a disposable Chrome process."""
from contextlib import closing
import json
from pathlib import Path
from queue import Queue
import secrets
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

from firebase_admin import auth, messaging
from detection_engine.binding import Binding
from detection_engine.contract import Source
from detection_engine.delivery import encode
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators
from detection_engine.push import Dispatch
from detection_engine.hosted import watch_registrations


def run(sdk, browser):
    binding = Binding.parse(encode(json.loads(Path("simulation/inventory.example.json").read_text())["bindings"][0]))
    adapter = SimpleNamespace(client=sdk.client, binding=binding, guard=sdk.guard, charge=sdk.charge)
    password = secrets.token_urlsafe(24)
    def exchange(value, expected):
        browser.stdin.write(json.dumps(value)+"\n")
        browser.stdin.flush()
        actual=browser.stdout.readline().strip()
        assert actual == expected, expected

    exchange(password,"new-user")
    uid=auth.get_user_by_email("assigned@example.invalid",app=sdk.app).uid
    auth.update_user(uid,email_verified=True,app=sdk.app)
    exchange("verified","no-grant")
    auth.set_custom_user_claims(uid, {"fireguard_buildings":True}, app=sdk.app)
    provider = Mock()
    provider.eligible.return_value = True
    with closing(Dispatch(":memory:",adapter,provider,approved={uid:"occupant"})) as worker:
        def ref(key):
            return sdk.client.document(worker.base+"/"+key)
        ref("members/"+uid).create({"role":"occupant"})
        registrations=Queue()
        watch=watch_registrations(worker,registrations)
        try:
            exchange("assigned","registered")
            assert registrations.get(timeout=8)==uid
        finally:
            watch.unsubscribe()
        key = binding.rooms[0]+"_"+"c"*24
        stamp = int(time.time()*1000)
        ref("routes/"+binding.rooms[0]).create(binding.public())
        ref("incidents/"+key).create(dict(site=binding.site,room=binding.rooms[0],incident="c"*24,
            kind="incident",action="open",receipt="b"*64,severity="WARNING",verifiedMs=stamp,
            acquisition=binding.acquisition_id,session=binding.demo_id))
        result=worker.deliver(key,uid,stamp)
        assert result=="unconfirmed", result
        worker.verify_installation("unauthorized")
        provider.send.assert_not_called()
        worker.verify_installation(uid)
        worker.verify_installation(uid)
        provider.send.assert_called_once()
        fid, probe, seconds = provider.send.call_args.args
        assert set(probe)=={"channel","proof","mode"} and probe["mode"]=="verify" and seconds==60
        assert fid==worker.get("subscriptions",uid)["fid"]
        exchange(probe,"confirmed")
        assert not ref("pushChallenges/"+uid).get().exists
        provider.send.reset_mock()
        worker.queue(key)
        worker.queue(key)
        assert worker.poll()=="accepted" and worker.poll()=="idle"
        provider.send.assert_called_once()
        assert provider.send.call_args.args[1]["site"]=="North"
        ref("members/"+uid).delete()
        assert worker.deliver(key,uid,stamp)=="unassigned"
        ref("members/"+uid).create({"role":"occupant"})
        provider.eligible.return_value = False
        assert worker.deliver(key,uid,stamp)=="ineligible"
        provider.eligible.return_value = True
        saved=worker.get("subscriptions",uid)
        exchange("logout","logged-out")
        assert not ref("subscriptions/"+uid).get().exists
        assert not ref("pushOwners/"+fid).get().exists
        assert worker.deliver(key,uid,stamp)=="disabled"
        provider.send.assert_called_once()
        assert browser.wait(timeout=15)==0
        # An obsolete FID must not disable a replacement subscription.
        sub=ref("subscriptions/"+uid)
        sub.create(saved)
        ref("pushOwners/"+fid).create(dict(uid=uid,updated=saved["updated"],channel=saved["channel"]))
        def replaced(*args):
            sub.update({"channel":"9"*32})
            raise messaging.UnregisteredError("fixture")
        provider.send.side_effect=replaced
        try:
            worker.deliver(key,uid,stamp)
            raise AssertionError("expected invalid installation")
        except messaging.UnregisteredError:
            assert sub.get().get("channel")=="9"*32
        sub.set(saved)
        provider.send.side_effect=messaging.UnregisteredError("fixture")
        try:
            worker.deliver(key,uid,stamp)
            raise AssertionError("expected invalid installation")
        except messaging.UnregisteredError:
            assert not sub.get().exists
        print("PASS stale FID retirement and replacement protection")
        print("PASS opt-in, protected proof, recipient isolation, member revocation, duplicate suppression, logout")


require_emulators()
with closing(FirestoreEmulator(Source("mock-serial:push",True))) as emulator:
    with subprocess.Popen(["node","detection-engine/tests/push_browser.mjs"],text=True,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
        try:
            run(emulator,child)
        finally:
            if child.poll() is None:
                child.kill()
