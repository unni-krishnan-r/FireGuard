"""No network. Exercise the two-recipient adapter and existing outbox together."""
from contextlib import closing
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import phone_drill as drill
finally:
    sys.path.pop(0)


@pytest.fixture
def phone(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT",drill.PROJECT)
    for key in ("GCLOUD_PROJECT","FIREBASE_CONFIG","GOOGLE_APPLICATION_CREDENTIALS",
                "FIREGUARD_COMMISSION","FIREGUARD_PUSH_APPROVAL","FIREGUARD_HOST_APPROVAL",
                "FIRESTORE_EMULATOR_HOST","FIREBASE_AUTH_EMULATOR_HOST","GOOGLE_CLOUD_UNIVERSE_DOMAIN"):
        monkeypatch.delenv(key,raising=False)
    project=object.__new__(drill.TestProject)
    project.app=object()
    project.members={"first":"occupant","second":"officer"}
    project.incident="a"*24
    project.binding=SimpleNamespace(environment="operational",site=drill.SITE,
                                    rooms=[drill.ROOM],acquisition_id="test")
    project.client=Mock(project=drill.PROJECT)
    remote={}
    for uid,role in project.members.items():
        remote["members/"+uid]={"role":role}
        remote["subscriptions/"+uid]={"fid":"c"+uid[0]*21,"channel":"a"*32}
    project.key=drill.ROOM+"_"+project.incident
    remote["incidents/"+project.key]=dict(site=drill.SITE,room=drill.ROOM,incident=project.incident,
                                           simulation=True,action="open",severity="WARNING")
    def document(path):
        assert path.startswith(drill.BASE+"/")
        return SimpleNamespace(get=lambda **kw:SimpleNamespace(to_dict=lambda:remote[path[len(drill.BASE)+1:]]))
    project.client.document=document
    project.targets=project.subscriptions()
    monkeypatch.setattr(drill.auth,"get_user",lambda uid,app:SimpleNamespace(
        email=project.members[uid]+"@example.invalid",email_verified=True,disabled=False,
        custom_claims={"fireguard_buildings":True}))
    monkeypatch.setattr(drill.messaging,"send",Mock())
    return project,remote


def test_phone_test_only_and_deduplicated_after_reopen(phone,tmp_path):
    p,_=phone
    for _ in range(2):
        with closing(drill.Dispatch(tmp_path/"outbox",p,p,tests=p.members,approved=p.members)) as out:
            out.queue(p.key)
            out.poll()
            out.poll()
            assert out.poll()=="idle"
    calls=drill.messaging.send.call_args_list
    assert len(calls)==2 and {c.args[0].fid for c in calls}==p.targets
    assert all(c.args[0].data["mode"]=="test" and c.args[0].data["site"]=="SIMULATION" for c in calls)


@pytest.mark.parametrize("case",["production","live","wrong_phone","closed","no_label","same_phone"])
def test_phone_test_fails_closed(phone,case,monkeypatch):
    p,remote=phone
    if case=="production":
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT","fireguard-2027")
    if case=="closed":
        remote["incidents/"+p.key]["action"]="close"
    if case=="no_label":
        del remote["incidents/"+p.key]["simulation"]
    if case=="same_phone":
        remote["subscriptions/second"]=remote["subscriptions/first"]
        p.targets=p.subscriptions()
    data=dict(mode="live" if case=="live" else "test",site=drill.SITE,room=drill.ROOM,
              incident=p.incident,severity="WARNING")
    with pytest.raises(ValueError):
        p.send("unassigned" if case=="wrong_phone" else next(iter(p.targets)),data,60)
    drill.messaging.send.assert_not_called()
