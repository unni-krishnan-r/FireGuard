"""Real SQLite atomicity, child exit, restart and acknowledgment experiments, local only."""
from contextlib import closing
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

from lab import Lab, BIND, CFG, MAX_E, R, ROOMS, SRC, finish, sample, start
from detection_engine.delivery import MockBackend
from detection_engine.runtime import Config, Runtime


def queued(rt):
    return dict(rt.rt.store.db.execute("SELECT id,checksum FROM pending"))


def before(path):
    with Lab(path=path) as rt:
        for q in range(1,11):
            for room in ROOMS:
                rt.send(7,sample(q,2*q,room,t=66 if room==R and q==10 else None))
        assert rt.rt.health()["active"]==1
        return rt.rt.monitor.rooms[SRC,R].incident,queued(rt)


def stop_child(path,phase):
    # Never target arbitrary devices/checkpoints from the subprocess entry point.
    assert __debug__ and path.resolve().parent.parent==Path(tempfile.gettempdir()).resolve()
    assert path.parent.name.startswith("fg-epoch-crash-") and path.name=="test.sqlite"
    assert (path.parent/"trial-only").is_file()
    with Lab(path=path) as rt:
        store=rt.rt.store
        if phase=="inside":
            store.failpoint="inside"
        if phase=="committed":
            store.promote=lambda:os._exit(82)
        rt.send(8,sample(1,22,ROOMS[1],t=66))
        if phase=="received":
            row=store.next_delivery(time.time())
            with (path.parent/"receipt.json").open("x") as f:
                f.write(row[1])
                f.flush()
                os.fsync(f.fileno())
            os._exit(83)
    raise AssertionError("missed fault")


def crash(phase,exitcode):
    with tempfile.TemporaryDirectory(prefix="fg-epoch-crash-") as folder:
        path=Path(folder)/"test.sqlite"
        (path.parent/"trial-only").touch()
        prior,keys=before(path)
        done=subprocess.run([sys.executable,"-B",__file__,"--child",str(path),phase],timeout=30)
        assert done.returncode==exitcode
        with Lab(path=path) as rt:
            store=rt.rt.store
            assert store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
            prefix=queued(rt)
            assert keys.items()<=prefix.items()
            room=ROOMS[1]
            if phase=="inside":
                assert prefix==keys and rt.heads[room]==(7,10) and rt.rt.health()["active"]==1
                assert rt.send(8,sample(1,22,room,t=66))[0].severity=="CRITICAL"
            else:
                assert rt.heads[room]==(8,1) and len(prefix)==len(keys)+4
                assert rt.send(8,sample(1,24,room,t=66)) is None
            assert rt.send(7,sample(110,26,room,t=66)) is None
            assert rt.rt.health()["active"]==2
            assert rt.rt.monitor.rooms[SRC,R].incident==prior
            expected=queued(rt)
            # Cold restore enters STARTUP. The first critical reading during MQ-2
            # warmup changes health as well as severity and incident state.
            assert len(expected)==len(keys)+4
            added=[json.loads(body) for key,body in store.db.execute("SELECT id,body FROM pending")
                   if key not in keys]
            assert sorted(m["kind"] for m in added)==["health","incident","severity","telemetry"]
            assert all(m["room"]==room and m["at_s"]==22 for m in added)
            sink=MockBackend()
            if phase=="received":
                msg=json.loads((path.parent/"receipt.json").read_text())
                assert msg["idempotency_key"] in expected and sink.send(msg).accepted
            assert store.deliver(sink,budget=200)==len(expected)
            assert not queued(rt) and set(expected)==set(sink.received)
            ids={r:rt.rt.monitor.rooms[SRC,r].incident for r in ROOMS}
        with Lab(path=path) as rt:
            assert ids=={r:rt.rt.monitor.rooms[SRC,r].incident for r in ROOMS}
            assert rt.heads[room]==(8,1) and not queued(rt)
        return dict(exit=exitcode,original=len(keys),recovered=len(prefix),unique=len(sink.received),
                    open_after=2,remaining=0)


def damaged(folder):
    denied=[]
    for name in ("identity_missing","digest","binding","stock_v2","latest_invalid"):
        path=folder/(name+".sqlite")
        before(path)
        if name=="latest_invalid":
            with Lab(path=path) as rt:
                assert rt.send(MAX_E,sample(1,22,t=66,h=101))
                prior=queued(rt)
            with Lab(path=path) as rt:
                assert rt.heads[R]==(MAX_E,1)
                assert rt.send(MAX_E,sample(1,24,t=66,h=101)) is None
                assert rt.send(7,sample(20,26)) is None and queued(rt)==prior
                assert rt.send(MAX_E,sample(2,28))[0].severity=="CRITICAL"
            continue
        if name in ("identity_missing","digest"):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM identity_lab" if name=="identity_missing" else
                           "UPDATE identity_lab SET checksum='synthetic-corruption'")
        try:
            if name=="stock_v2":
                with Runtime(Config(database=path,settings=CFG,binding=BIND,continuity=True)):
                    raise AssertionError("old reader opened lab store")
            else:
                b=replace(BIND,acquisition_id=BIND.acquisition_id[:-1]+"6") if name=="binding" else BIND
                with Lab(path=path,binding=b):
                    raise AssertionError("opened invalid state")
        except ValueError:
            denied.append(name)
    assert len(denied)==4
    return dict(denied=denied,invalid_cursor_durable=True,epoch_uint64_max_roundtrip=True)


def backlog(path):
    class Offline(MockBackend):
        binding=BIND
        def send(self,msg):
            if self.down:
                super().send(msg)  # receiver persisted but ACK lost
                raise ConnectionError("test interruption")
            return super().send(msg)
    sink=Offline()
    sink.down=True
    with Lab(path=path,hybrid=True) as rt, Lab(hybrid=True) as control:
        worker=rt.rt.start_delivery(lambda:sink,budget=400,rate=100)
        for tick in range(36):
            epoch,q=divmod(tick,12)
            for k,r in enumerate(ROOMS):
                x=sample(q+1,2*(tick+1),r,t=66 if 11<=tick<=13 else None,
                         g=-1 if tick<15 else 305+q%5)
                assert rt.send(epoch+1,x)==control.send(epoch+1,x)
            if tick==0:
                deadline=time.monotonic()+4
                while not worker.paused:
                    worker.poll()
                    assert time.monotonic()<deadline
                    time.sleep(.002)
                assert worker.paused=="adapter_error"
        assert len(sink.received)==1 and rt.rt.counts["open"]==rt.rt.counts["close"]==3
        expected=queued(rt)
        counts=rt.rt.store.counts()
        assert counts["deferred"]>0
    sink.down=False
    with Lab(path=path,hybrid=True) as rt:
        assert queued(rt)==expected and all(value==(3,12) for value in rt.heads.values())
        assert rt.rt.store.deliver(sink,budget=400)==len(expected)
        assert set(sink.received)==set(expected) and not queued(rt)
    return dict(identical_decisions=108,queue_before_reopen=counts,distinct_acks=len(expected),
                after_reconnect=0,open=3,closed=3)


def reopens(path):
    # Multiple restarts without clearing the three held incidents; rotate rooms independently.
    epochs={r:1 for r in ROOMS}
    seq={r:0 for r in ROOMS}
    ids={}
    checkpoints=0
    for cycle in range(48):
        with Lab(path=path) as rt:
            for r in ROOMS:
                if cycle:
                    assert rt.heads[r]==(epochs[r],seq[r])
                    assert rt.send(epochs[r],sample(seq[r],cycle*6+1,r)) is None
                    if r==ROOMS[cycle%3]:
                        epochs[r]+=1
                        seq[r]=0
                seq[r]+=1
                out=rt.send(epochs[r],sample(seq[r],cycle*6+2,r,t=66 if cycle==0 else None))[0]
                assert out.severity=="CRITICAL" and out.incident_id==ids.setdefault(r,out.incident_id)
                checkpoints+=1
            assert len(set(ids.values()))==3
    return dict(reopens=47,commits=checkpoints,active_ids_retained=3,replays_suppressed=141)


if __name__=="__main__":
    logging.disable(logging.CRITICAL)
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    if sys.argv[1]=="--child":
        stop_child(Path(sys.argv[2]),sys.argv[3])
    else:
        env=start()
        cuts={phase:crash(phase,n) for n,phase in enumerate(("inside","committed","received"),81)}
        with tempfile.TemporaryDirectory(prefix="fg-epoch-sql-") as d:
            folder=Path(d)
            data=dict(cuts=cuts,integrity=damaged(folder),network=backlog(folder/"network.sqlite"),
                      repeated=reopens(folder/"repeated.sqlite"),sqlite_version=sqlite3.sqlite_version)
        finish(env,"recovery.json",data)
