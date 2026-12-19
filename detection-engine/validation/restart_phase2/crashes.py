"""Injected exits in disposable child processes. No private databases or in-place upgrades."""
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from support import KEYS, R, ROOMS, SRC, RestartRuntime, config, finish, item, reply, send, wire
from detection_engine.runtime import Runtime

cuts={"before_evidence_commit":91,"before_write":92,"in_proof_transaction":93,
      "commit_before_promote":94,"after_promote":95}


def die(stage):
    os._exit(cuts[stage])


def child(folder, stage):
    assert folder.resolve().parent == Path(tempfile.gettempdir()).resolve()
    assert folder.name.startswith("fg3-cuts-") and (folder/"synthetic").is_file()
    with RestartRuntime(config(folder/"store"),KEYS) as rt:
        store = rt.store
        if stage=="before_evidence_commit":
            original=store._write
            def cut(*args):
                original(*args)
                assert store.db.in_transaction
                die(stage)
            store._write=cut
        packet=wire(2,1,ROOMS[1],t=66,g=-1)
        rt.process(item(packet,6))
        response=reply(rt.requests()[0],packet)
        if stage=="before_write":
            die(stage)
        if stage=="in_proof_transaction":
            original=store._stage
            def cut(*args):
                original(*args)
                assert store.db.in_transaction and not store.unresolved(ROOMS[1])
                die(stage)
            store._stage=cut
        if stage=="commit_before_promote":
            store.promote=lambda:die(stage)
        assert rt.process(item(response,6.02))[0].severity=="CRITICAL"
        if stage=="after_promote":
            die(stage)
    raise AssertionError("fault injection missed")


def run(stage):
    with tempfile.TemporaryDirectory(prefix="fg3-cuts-") as tmp:
        folder=Path(tmp)
        (folder/"synthetic").touch()
        cfg=config(folder/"store")
        target=ROOMS[1]
        with RestartRuntime(cfg,KEYS) as rt:
            for r in ROOMS:
                s=send(rt,wire(1,2,r,t=66 if r==R else 26),4)
                if r==R:
                    first=s.incident_id
            before=dict(rt.store.db.execute("SELECT id,checksum FROM pending"))
        p=subprocess.run([sys.executable,"-B",__file__,"child",tmp,stage],timeout=30)
        assert p.returncode==cuts[stage]
        with RestartRuntime(cfg,KEYS) as rt:
            store=rt.store
            assert store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert rt.monitor.rooms[SRC,R].incident==first and not rt.gate.pending
            prefix=dict(store.db.execute("SELECT id,checksum FROM pending"))
            assert before.items()<=prefix.items()
            resolved=stage in ("commit_before_promote","after_promote")
            unresolved=store.unresolved(target)
            assert unresolved==int(stage in ("before_write","in_proof_transaction"))
            assert rt.gate.heads[target].generation==1+resolved
            assert len(prefix)==len(before)+4*resolved
            assert rt.health()["active"]==1+resolved
            # Replay is only an experiment. No receiver can regenerate a missing input.
            packet=wire(2,1,target,t=66,g=-1)
            if resolved:
                assert rt.process(item(packet,7)) is None and not rt.requests()
            else:
                assert send(rt,packet,7).severity=="CRITICAL"
            assert not store.unresolved(target)
            final=dict(store.db.execute("SELECT id,checksum FROM pending"))
            assert len(final)==len(before)+4 and rt.health()["active"]==2
        with RestartRuntime(cfg,KEYS) as rt:
            assert final==dict(rt.store.db.execute("SELECT id,checksum FROM pending"))
            assert rt.gate.heads[target].generation==2 and rt.health()["active"]==2
        return dict(exit=p.returncode,before=len(before),recovered=len(prefix),
                    unresolved_on_reopen=unresolved,after=len(final),replay_required=not resolved)


def migration():
    with tempfile.TemporaryDirectory(prefix="fg3-migration-") as tmp:
        cfg=config(Path(tmp)/"legacy")
        with Runtime(cfg) as rt:
            assert rt.store.version==2
        content=cfg.database.read_bytes()
        try:
            RestartRuntime(cfg,KEYS)
        except ValueError:
            pass
        else:
            raise AssertionError
        assert content==cfg.database.read_bytes()
        newer=replace(cfg,database=Path(tmp)/"new")
        with RestartRuntime(newer,KEYS) as rt:
            assert not rt.gate.heads
            assert send(rt,wire(27,5),10)
        try:
            Runtime(newer)
        except ValueError:
            pass
        else:
            raise AssertionError
        with Runtime(cfg) as previous:
            assert previous.store.version==2
    return dict(original_bytes_unchanged=True,older_reader_refused=True,new_reader_refused_v2=True)


if __name__=="__main__":
    if sys.argv[1]=="child":
        child(Path(sys.argv[2]),sys.argv[3])
    else:
        finish("crashes",dict(cuts={stage:run(stage) for stage in cuts},migration=migration()))
