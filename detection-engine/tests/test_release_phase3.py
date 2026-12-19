"""Offline security boundaries, using only public deterministic test vectors."""
from dataclasses import replace
import json
import sqlite3
from unittest.mock import Mock

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from detection_engine import gateway, operational as op, proof, review
from detection_engine.delivery import encode, fingerprint
from detection_engine.runtime_status import SCHEMA
from test_restart import BIND, KEYS, ROOMS, R, SRC, RestartRuntime, config, item, reply, send, tick, wire
from test_commission import BINDING, plan, safe, sdk

# Known test bytes. No random enrollment, no persistent signing keys.
VECTORS = {k: Ed25519PrivateKey.from_private_bytes(bytes([n])*32)
           for n,k in enumerate(("alpha","bravo","charlie"),71)}
KEYRING = {k:v.public_key().public_bytes_raw().hex() for k,v in VECTORS.items()}


def owner(cfg):
    return RestartRuntime(cfg, KEYS, reviewers=KEYRING)


def sign(card, actor="alpha", action="ack", nonce="test", **changes):
    p = {k:card[k] for k in ("room","evidence","revision","context")}
    p.update(actor=actor, action=action, support=fingerprint("example evidence"),
             request=fingerprint(actor+action+nonce), ack="" if action=="ack" else card["ack"],
             reason="investigating" if action=="ack" else "site_checked")
    p.update(changes)
    return dict(p, signature=VECTORS[actor].sign(review.DOMAIN+encode(p).encode()).hex())


def seed(rt):
    incident = send(rt,wire(1,1,t=66),1).incident_id
    rt.process(item(wire(2,1,t=66),3))
    rt.requests()
    tick(rt,5)
    return incident


def test_disposition_is_historical_only(tmp_path):
    cfg=config(tmp_path/"db")
    with owner(cfg) as rt:
        incident=seed(rt)
        ack=sign(rt.review_cards(R)[0])
        first=rt.review(ack)
        assert rt.review(ack)==first and rt.store.unresolved(R)==1
        card,=rt.review_cards(R)
        resolution=sign(card,"bravo","reconcile")
        with pytest.raises(ValueError):
            rt.review(resolution)
        for i in range(2,11):
            assert send(rt,wire(2,i,g=310+i),2*i+3).incident_id==incident
        assert rt.store.unresolved(R)==1
    with owner(cfg) as rt:
        assert rt.review(ack)==first
        assert rt.health()["active"]==1
        receipt=rt.review(resolution)
        assert rt.review(resolution)==receipt and not rt.review_cards(R)
        assert rt.health()["active"]==1 and rt.store.unresolved(R)==0
        assert rt.store.db.execute("SELECT body,first_cause FROM evidence WHERE id=?",
                                   (card["evidence"],)).fetchone()==(wire(2,1,t=66).hex(),"pending")
        assert rt.store.db.execute("SELECT cause,first_cause FROM evidence WHERE cause='verified'").fetchone()==("verified","pending")
    with owner(cfg) as rt:
        assert rt.review(resolution)==receipt
        for i in range(11,14):
            assert send(rt,wire(2,i,g=300+i),2*i+3).incident_id==incident
        provisional=send(rt,wire(2,14,g=314),31)
        assert provisional.incident_id==incident and "RECOVERY_PROVISIONAL" in provisional.reasons
        assert send(rt,wire(2,15,g=315),33).incident_id is None
        rt.process(item(wire(2,1,t=66),35))
        assert rt.store.unresolved(R)==1 and rt.review(resolution)==receipt
        assert rt.review_cards(R)[0]["ack"]==""
        assert rt.store.db.execute("SELECT count(*) FROM reviews").fetchone()==(2,)


@pytest.mark.parametrize("fault",["wrong_room","stale","forged","reused","foreign","no_ack",
                                  "same_actor","pending","other_context","bad_reason","extra","no_support"])
def test_no_unauthorized_disposition(tmp_path,fault):
    with owner(config(tmp_path/"s")) as rt:
        seed(rt)
        ack=sign(rt.review_cards(R)[0])
        rt.review(ack)
        send(rt,wire(2,2),6)
        card,=rt.review_cards(R)
        opts={"wrong_room":{"room":ROOMS[1]},"stale":{"revision":"2"*64},
              "other_context":{"context":"1"*64},"bad_reason":{"reason":"ignore"},
              "no_support":{"support":""},"reused":{"request":ack["request"]},
              "no_ack":{"ack":"1"*64},"extra":{"freeform":"text"}}
        p=sign(card,"alpha" if fault=="same_actor" else "bravo","reconcile",**opts.get(fault,{}))
        if fault=="forged":
            p["support"]="d"*64
        if fault=="foreign":
            p["actor"]="outsider"
        if fault=="pending":
            rt.process(item(wire(2,3),7))
        with pytest.raises(ValueError):
            rt.review(p)
        assert rt.health()["active"]==1 and rt.store.unresolved(R)==1


@pytest.mark.parametrize("fault",["untrusted","generation","clock","conflict"])
def test_unsafe_evidence_stays_open(tmp_path,fault):
    with owner(config(tmp_path/"s")) as rt:
        send(rt,wire(2,1),2)
        raw=wire(0 if fault=="generation" else 2,2,t=66,boot=45 if fault=="conflict" else None)
        if fault=="untrusted":
            raw=raw[:-1]+bytes([raw[-1]^1])
        rt.process(item(raw,1 if fault=="clock" else 4))
        send(rt,wire(3,1),6)
        rt.review(sign(rt.review_cards(R)[0]))
        with pytest.raises(ValueError):
            rt.review(sign(rt.review_cards(R)[0],"bravo","reconcile"))
        assert rt.store.unresolved(R)==1


@pytest.mark.parametrize("damage",["DELETE FROM reviews","UPDATE reviews SET action='reconcile'",
                                    "UPDATE review_head SET session=0","UPDATE reviews SET logged_ns=1",
                                    "UPDATE evidence SET first_cause='duplicate'","PRAGMA user_version=3"])
def test_fail_closed_journal(tmp_path,damage):
    cfg=config(tmp_path/"s")
    with owner(cfg) as rt:
        seed(rt)
        rt.review(sign(rt.review_cards(R)[0]))
        with rt.store.db:
            rt.store.db.execute(damage)
    with pytest.raises(ValueError):
        owner(cfg)


def test_authority_pinned_and_default_denied(tmp_path):
    cfg=config(tmp_path/"s")
    with RestartRuntime(cfg,KEYS) as rt:
        seed(rt)
        with pytest.raises(ValueError):
            rt.review(sign(rt.review_cards(R)[0]))
    with pytest.raises(ValueError):
        owner(cfg)
    with pytest.raises(ValueError):
        review.roster(dict(KEYRING,bravo=KEYRING["alpha"]))


def test_collision_after_expiry_and_cold_reopen(tmp_path,monkeypatch):
    monkeypatch.setattr(proof.secrets,"token_bytes",lambda n:bytes(n))
    cfg=config(tmp_path/"s")
    raw=wire(1,1,t=66)
    with owner(cfg) as rt:
        rt.process(item(raw,1))
        old=reply(rt.requests()[0],raw)
        rt.process(item(raw,2.1))
        later=reply(rt.requests()[0],raw)
        assert later!=old and rt.process(item(old,2.2)) is None
    with owner(cfg) as rt:
        rt.process(item(raw,3))
        new=reply(rt.requests()[0],raw)
        assert len({old,later,new})==3
        for stale in (old,later):
            assert rt.process(item(stale,3.1)) is None
        assert rt.process(item(new,3.2))[0].severity=="CRITICAL"
        assert rt.store.unresolved(R)==0


def test_offline_operator_interface(tmp_path,monkeypatch):
    monkeypatch.setattr(gateway,"ports",lambda:pytest.fail("port enumeration"))
    binding=replace(BIND,environment="operational",gateway="test")
    for path,data in (("reg",binding.public()),("roster",KEYRING),
                      ("fake",dict(acquisition_id=BIND.acquisition_id,
                                   nodes={n:KEYS[r].hex() for r,n in BIND.nodes}))):
        (tmp_path/path).write_text(encode(data))
    args=gateway.arguments(["live","--port","OFFLINE","--review-only","--source","test",
        "--continuity","--db",str(tmp_path/"s"),"--binding",str(tmp_path/"reg"),
        "--restart-keys",str(tmp_path/"fake"),"--review-roster",str(tmp_path/"roster"),
        *[x for r in ROOMS for x in ("--room",r)]])
    cfg=replace(gateway.configuration(args,"unknown"),binding=binding)
    with owner(cfg) as rt:
        rt.process(replace(item(wire(1,1,t=66),1),source=binding.source))
    card,=gateway.run(args)["rooms"][R]["cards"]
    args.review_request=tmp_path/"ack"
    args.review_request.write_text(encode(sign(card)))
    result=gateway.run(args)
    assert result["receipt"] and result["rooms"][R]["cards"][0]["ack"]
    assert not any(k.hex() in encode(result) for k in KEYS.values())
    args.review_request.write_text('{"actor":"a","actor":"b"}')
    with pytest.raises(ValueError):
        gateway.run(args)


def test_minimal_commissioning_roles(tmp_path,sdk,monkeypatch):
    p=plan(tmp_path)
    sender, reporter=p.event_writer(),p.status_writer(BINDING)
    with pytest.raises(ValueError):
        reporter.send({})
    with pytest.raises(ValueError):
        sender.publish({})
    with pytest.raises(ValueError):
        reporter.publish(dict(schema=SCHEMA,binding=BINDING.public(),extra="invalid"))
    assert sdk.saved=={} and p.budget.usage()=={}
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS","disallowed")
    with pytest.raises(ValueError):
        reporter.ensure_binding()
    assert sdk.saved=={}


def test_owner_is_never_the_firestore_principal(tmp_path,safe,monkeypatch):
    from google.oauth2.credentials import Credentials as User
    p=plan(tmp_path)
    with pytest.raises(ValueError):
        op._credentials(p,"unapproved")
    seen=Mock(return_value=object())
    monkeypatch.setattr(op,"Credentials",seen)
    monkeypatch.setattr(op.google.auth,"default",lambda **kw:(object(),p.project))
    with pytest.raises(ValueError):
        op._credentials(p,p.reporter)
    user=User(None)
    monkeypatch.setattr(op.google.auth,"default",lambda **kw:(user,p.project))
    for target in (p.reporter,p.sender):
        assert op._credentials(p,target) is not user
        assert seen.call_args.kwargs==dict(source_credentials=user,target_principal=target,
            target_scopes=["https://www.googleapis.com/auth/datastore"],lifetime=900)
    with pytest.raises(ValueError):
        (tmp_path/"other").mkdir()
        plan(tmp_path/"other",limit=20000).validate()
