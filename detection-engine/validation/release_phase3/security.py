"""Bounded review interleavings, process cuts, mutation, repeated entropy and radio races."""
from collections import Counter
from dataclasses import replace
from itertools import product
from pathlib import Path
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
from common import KEYS, SRC, ROOMS, R, config, finish, item, reply, send, tick, wire
from detection_engine.proof import Gate, decode_frame, Proof, Observation
from test_release_phase3 import owner, seed, sign

SEED=310402


def exercise(path):
    outcomes=Counter()
    for i,ops in enumerate(product("AVRDX",repeat=4)):
        cfg=config(path/f"case{i}")
        rt=owner(cfg)
        started=seed(rt)
        card,=rt.review_cards(R)
        ack=sign(card)
        resolution=sign(dict(card,ack=ack["request"]),"bravo","reconcile")
        a=v=r=d=False
        for j,op in enumerate(ops):
            if op in "AR":
                valid=(a or not d) if op=="A" else (r or (a and v and not d))
                try:
                    rt.review(ack if op=="A" else resolution)
                except ValueError:
                    assert not valid,(ops,j)
                    outcomes["refused"]+=1
                else:
                    assert valid,(ops,j)
                    if op=="A":
                        a=True
                    else:
                        r=True
                    outcomes["accepted_or_repeat"]+=1
            elif op=="D":
                rt.process(item(wire(2,1,t=66),7+2*j))
                d=True
            elif op=="V":
                send(rt,wire(3+j,1),7+2*j)
                v=True
            else:
                rt.__exit__(None,None,None)
                rt=owner(cfg)
                outcomes["reopens"]+=1
            assert rt.store.unresolved(R)==int(d or not r),(ops,j)
            assert rt.monitor.rooms[SRC,R].incident==started
            assert rt.store.db.execute("SELECT count(*) FROM reviews").fetchone()[0]==a+r
            outcomes["prefix_checks"]+=1
        rt.__exit__(None,None,None)
        cfg.database.unlink()
        outcomes["paths"]+=1
    return outcomes


def crash(path,cut):
    assert path.parent.parent.resolve()==Path(tempfile.gettempdir()).resolve()
    assert path.parent.name.startswith("fg3-hard-") and path.name in ("inside","after")
    with owner(config(path)) as rt:
        seed(rt)
        send(rt,wire(2,2),6)
        rt.review(sign(rt.review_cards(R)[0]))
        request=sign(rt.review_cards(R)[0],"bravo","reconcile")
        if cut=="inside":
            rt.store._set_head=lambda *_:os._exit(71)
        rt.review(request)
        os._exit(72)


def kills(path):
    result={}
    for cut,code in (("inside",71),("after",72)):
        db=path/cut
        assert subprocess.run([sys.executable,"-B",__file__,"child",str(db),cut],
                              timeout=60).returncode==code
        with owner(config(db)) as rt:
            assert rt.health()["active"]==1
            n=rt.store.unresolved(R)
            assert n==int(cut=="inside")
            row=rt.store.db.execute("SELECT payload FROM reviews WHERE action='ack'").fetchone()
            import json
            p=json.loads(row[0])
            request=sign(dict(p,ack=p["request"]),"bravo","reconcile")
            assert rt.review(request)==rt.review(request)
            assert rt.store.unresolved(R)==0 and rt.health()["active"]==1
            assert rt.store.db.execute("SELECT count(*) FROM reviews").fetchone()==(2,)
            result[cut]=dict(before_retry=n,after_retry=0,active=1,events=2,exit=code)
    return result


def decode(raw):
    return decode_frame("DATA3,"+raw.hex(),SRC,KEYS)


def packets():
    rng=random.Random(SEED)
    c=Counter()
    raw=wire(1,9,t=66)
    gate=Gate(KEYS)
    sample=decode(raw)
    nonces=set()
    prior=None
    with patch("detection_engine.proof.secrets.token_bytes",lambda n:bytes(n)):
        for i in range(8192):
            if not i%32:
                gate=Gate(KEYS,session=1+i//32)
            t=i*2
            ask=gate.receive(sample,t)
            proof=decode(reply(ask.request,raw))
            assert proof.nonce not in nonces
            nonces.add(proof.nonce)
            if prior:
                assert gate.receive(prior,t+.25).kind=="unmatched_proof"
            prior=proof
    c["distinct_fixed_rng"]=len(nonces)
    c["old_proofs_refused"]=len(nonces)-1
    gate.counter=2**64-1
    try:
        gate.receive(sample,20000)
        raise AssertionError
    except OverflowError:
        c["counter_exhaustion_stop"]=1
    for _ in range(20000):
        data=bytearray(rng.choice((raw,reply(ask.request,raw))))
        for bit in rng.sample(range(len(data)*8),rng.randint(1,6)):
            data[bit//8]^=1<<(bit%8)
        try:
            f=decode(data)
        except ValueError:
            c["bad_frame"]+=1
        else:
            assert isinstance(f,Observation) and not f.authentic
            c["untrusted_advisory"]+=1
    for i in range(30000):
        room=ROOMS[i%3]
        data=wire(1,i+1,room,t=66)
        gate=Gate(KEYS)
        # ms from sampling to receipt, forward radio delay, proof return and next boot.
        age=rng.randrange(2301)
        forward=rng.randrange(701)
        back=rng.randrange(701)
        restart=rng.randrange(3001)
        superseded=min(restart,2000)
        ask=gate.receive(decode(data),age/1000)
        if age+forward>=superseded:
            c["no_longer_latest"]+=1
            continue
        proof=decode(reply(ask.request,data))
        assert gate.receive(replace(proof,room=ROOMS[(i+1)%3]),age/1000).kind=="unmatched_proof"
        c["cross_room_refused"]+=1
        end=age+forward+back
        if end>superseded and rng.randrange(2):
            newer=wire(2,1,room) if restart<=2000 else wire(1,i+2,room)
            gate.receive(decode(newer),superseded/1000)
            c["supersession_seen"]+=1
        result=gate.receive(proof,end/1000)
        if result.kind=="verified":
            assert forward+back<=1000 and age+forward<superseded
            c["valid_at_response"]+=1
            if end>superseded:
                c["old_at_receipt_hidden_change"]+=1
                c["hidden_restart" if restart<=2000 else "hidden_sample"]+=1
            assert gate.receive(proof,end/1000).kind!="verified"
        else:
            c["expired_or_replaced"]+=1
    return c


def backlog(path):
    cfg=config(path/"flood")
    result={}
    with owner(cfg) as rt:
        seed(rt)
        try:
            with owner(cfg):
                raise AssertionError
        except sqlite3.OperationalError:
            result["second_owner_rejected"]=True
        for i in range(4096):
            rt.process(item(wire(3,i+1,t=66),10+2*i))
        assert len(rt.gate.pending)==len(rt.outgoing)==1
        assert len(rt.review_cards(R))==50
        assert rt.store.unresolved(R)==4097
        result["pages"]=result["cards"]=0
        after=""
        while cards:=rt.review_cards(R,after):
            result["pages"]+=1
            result["cards"]+=len(cards)
            after=cards[-1]["evidence"]
        assert result["cards"]==4097
        rt.store.db.execute("CREATE TEMP TRIGGER full BEFORE INSERT ON evidence "
                            "BEGIN SELECT RAISE(ABORT,'full'); END")
        try:
            rt.process(item(wire(4,1,t=66),9000))
            raise AssertionError
        except sqlite3.Error:
            assert rt.failed and rt.failure=="persistence_error"
            result["injected_write_abort"]=True
    with owner(cfg) as rt:
        assert rt.store.unresolved(R)==4097 and rt.health()["active"]==1
        result["db_bytes"]=cfg.database.stat().st_size
        result["reopened"]=4097
    return result


if __name__=="__main__":
    if sys.argv[1]=="child":
        crash(Path(sys.argv[2]),sys.argv[3])
    else:
        with tempfile.TemporaryDirectory(prefix="fg3-hard-") as tmp:
            p=Path(tmp)
            finish("security",dict(seed=SEED,packets=packets(),cuts=kills(p),
                                   operator=exercise(p),flood=backlog(p)))
