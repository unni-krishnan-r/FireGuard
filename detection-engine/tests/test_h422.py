"""Only generated identities, mocked cloud calls and temporary local databases."""
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import sys
import json
from unittest.mock import Mock, patch
import pytest

from detection_engine.fg3_receipts import CommissionedRuntime
from detection_engine.witness import Witness, RemoteAnchor
from detection_engine.boot_trial import WitnessReadUnavailable
from detection_engine.push import FCM
from detection_engine import push
from detection_engine import hosted
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from prepare_hosted import render
from test_boot_trial import offer,readback,challenge
from test_fg3_commission import exchange,setup_cfg
from test_commission import plan, safe, sdk
from test_restart import KEYS,R,wire


def test_commissioned_bounded_witness(tmp_path,monkeypatch,sdk):
    cfg=setup_cfg(tmp_path/"receiver",True)
    b=replace(cfg.binding,nodes=cfg.binding.nodes[:1],relay="fg-example.firebaseio.com")
    monkeypatch.setenv("FIREGUARD_COMMISSION",b.destination+"/"+b.demo_id)
    writer=replace(plan(tmp_path),binding=b).event_writer()
    anchor=RemoteAnchor(writer)
    ref=Mock()
    saved={}
    def update(data,**kw):
        saved.update(data)
    ref.create.side_effect=ref.update.side_effect=update
    ref.get.return_value=SimpleNamespace(exists=True,to_dict=lambda:saved,update_time=1)
    anchor.ref=ref
    sdk.write_option=Mock()
    release=dict(binding=b.public(),first=2,through=2,chain="a"*64,local="b"*64,
                 roomImage="c"*64,gatewayImage="d"*64,peer=(9).to_bytes(16,"little").hex())
    path=tmp_path/"witness"
    cfg=replace(cfg,binding=b,outbox_limit=100)
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        rt.store.transport="rtdb"
        exchange(rt,wire(1,1),2)
        witness=Witness(rt,path,anchor,release)
        witness.enroll()
        witness.verify()
        ref.get.side_effect=TimeoutError()
        with pytest.raises(WitnessReadUnavailable):
            witness.receive(offer(witness),3)
        assert not ref.update.called
        ref.get.side_effect=None
        with pytest.raises(ValueError):
            witness.receive(offer(witness,boot=9),3)
        grant=witness.receive(offer(witness),3)
        witness.receive(readback(witness,grant),4)
        witness.receive(challenge(witness,wire(2,1,t=float("nan"),g=-1),5),5.1)
        assert witness.head()[0]==2
    with CommissionedRuntime(cfg,{R:KEYS[R]}) as rt:
        rt.store.transport="rtdb"
        witness=Witness(rt,path,anchor,release)
        witness.verify()
        with pytest.raises(ValueError):
            witness.receive(offer(witness,floor=2,boot=4),6)
        with pytest.raises(ValueError):
            Witness(rt,path,anchor,dict(release,through=3)).verify()
        saved.clear()
        with pytest.raises(ValueError):
            witness.verify()


def test_fcm_data_only_no_provider_call():
    fcm=object.__new__(FCM)
    fcm.sdk=Mock()
    fcm.app=Mock()
    with patch.object(push.messaging,"send",return_value="stub") as send:
        assert fcm.send("dummy",{"mode":"test"},90)=="stub"
        message=send.call_args.args[0]
        assert message.fid=="dummy" and message.notification is None and message.webpush.headers=={"TTL":"90","Urgency":"high"}
        assert message.data=={"mode":"test"} and send.call_args.kwargs["app"] is fcm.app
    with patch.object(push.auth,"get_user",return_value=SimpleNamespace(disabled=True)):
        assert not fcm.eligible("recipient")


def test_inspect_never_activates_and_test_push_cannot_fall_back_to_live(tmp_path,monkeypatch,safe):
    inventory=json.loads((Path(__file__).resolve().parents[2]/"simulation/inventory.example.json").read_bytes())
    for fg4 in (False,True):
        policy,rules=render(json.dumps(inventory),fg4)
        assert ("fg4" in rules["rules"])==fg4
        for b in inventory["bindings"]:
            assert b["site"] in policy and b["demo_id"] in policy
            for lane in rules["rules"].values():
                for slot in lane["$acquisition"]["$room"].values():
                    for direction in (".read",".write"):
                        assert b["acquisition_id"] in slot[direction] and next(iter(b["nodes"])) in slot[direction]
    members={"student":"occupant","lead":"officer"}
    def write(file,data):
        (tmp_path/file).write_text(json.dumps(data))
    write("inventory.json",inventory)
    write("commission.json",dict(binding=inventory["bindings"][0],enabled=True))
    write("members.json",members)
    args=["worker",str(tmp_path),"test-push"]
    monkeypatch.setattr(sys,"argv",args+["--inspect"])
    for invalid in (None,{},{"student":"occupant","other":"officer"}):
        write("test-recipients.json",invalid)
        with pytest.raises(ValueError):
            hosted.main()
    write("test-recipients.json",members)
    hosted.main()
    monkeypatch.delenv("FIREGUARD_HOST_APPROVAL",raising=False)
    for action in ("provision","watch","register-push","live-push","test-push"):
        monkeypatch.setattr(sys,"argv",args[:-1]+[action])
        with pytest.raises(ValueError):
            hosted.main()


def test_registration_only_worker_never_polls_or_dispatches_incidents():
    dispatch=Mock(mode="live",base="fixture",approved={"allowed":"occupant"})
    watch=dispatch.sdk.client.collection.return_value.on_snapshot
    def subscribe(callback):
        changes=[SimpleNamespace(type=SimpleNamespace(name=kind),document=SimpleNamespace(id=uid))
                 for uid,kind in [("allowed","REMOVED"),("outsider","ADDED"),("allowed","MODIFIED")]]
        callback(None,changes,None)
        return watch.return_value
    watch.side_effect=subscribe
    stop=Mock()
    stop.is_set.side_effect=[False,True]
    hosted.register_only(dispatch,stop)
    dispatch.verify_installation.assert_called_once_with("allowed")
    dispatch.queue.assert_not_called()
    dispatch.poll.assert_not_called()
    dispatch.deliver.assert_not_called()
    watch.return_value.unsubscribe.assert_called_once()
