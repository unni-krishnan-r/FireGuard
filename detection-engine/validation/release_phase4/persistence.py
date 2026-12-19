"""Real v4 reader in a disposable source copy, v5 migration, SQLite crash boundaries."""
from pathlib import Path
from contextlib import closing
from dataclasses import replace
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from zipfile import ZipFile
from study import HERE, ROOT, KEYS, R, SRC, RestartRuntime, config, finish, send, wire
from detection_engine.fg3_upgrade import upgrade_v4
from test_release_phase3 import KEYRING, owner, sign
from test_phase4_incident import prefix
from test_phase4_references import normal

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def stage_sources(directory):
    # Import only the engine and synthetic tests from pinned public paths.
    entries=[line.split("  ",1) for line in (HERE/"entry.sha256").read_text().splitlines()]
    with ZipFile(HERE/"entry_sources.zip") as zipfile:
        for pin,name in entries:
            if name=="src/demo-sessions.json":
                data=(ROOT/name).read_bytes()
                assert hashlib.sha256(data).hexdigest()==pin
                (directory.parent/"src").mkdir()
                (directory.parent/name).write_bytes(data)
                continue
            if not name.startswith(("detection-engine/src/detection_engine/","detection-engine/tests/")) or not name.endswith(".py"):
                continue
            content=zipfile.read(name) if name in zipfile.namelist() else (ROOT/name).read_bytes()
            assert hashlib.sha256(content).hexdigest()==pin,name
            dest=directory/Path(name).relative_to("detection-engine")
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(content)

OLD="""
import sys
from pathlib import Path
sys.path[:0]=['src','tests']
from test_release_phase3 import owner, config, seed, R, SRC, sign
mode=sys.argv[1]
if mode=='refuse':
    try:
        with owner(config(Path('v5'))):
            raise AssertionError
    except ValueError:
        pass
else:
    with owner(config(Path(mode))) as rt:
        assert rt.store.version==4
        if mode=='v4':
            seed(rt)
            rt.review(sign(rt.review_cards(R)[0]))
        assert rt.store.unresolved(R)==1 and rt.review_cards(R)[0]['ack']
        print(rt.monitor.rooms[SRC,R].incident)
"""

def migrate(tmp):
    stage_sources(tmp)
    def old(stage):
        return subprocess.check_output([sys.executable,"-B","-I","-c",OLD,stage],cwd=tmp,timeout=40,text=True).strip()
    ident=old("v4")
    snap=tmp/"v4"
    pin=digest(snap)
    cfg=config(tmp/"v5")
    try:
        owner(config(snap))
        raise AssertionError
    except ValueError:
        pass
    for check,roster in (("0"*64, KEYRING),(pin,None)):
        try:
            upgrade_v4(snap,check,cfg,KEYS,reviewers=roster)
            raise AssertionError
        except ValueError:
            assert not cfg.database.exists()
    def inventory(path):
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
            return {table:db.execute("SELECT * FROM "+table+" ORDER BY rowid").fetchall()
                    for table in ("rooms","pending","verified","evidence","reviews")}
    old_rows=inventory(snap)
    upgrade_v4(snap,pin,cfg,KEYS,reviewers=KEYRING)
    assert inventory(cfg.database)==old_rows
    try:
        upgrade_v4(snap,pin,cfg,KEYS,reviewers=KEYRING)
        raise AssertionError
    except FileExistsError:
        pass
    old("refuse")
    with owner(cfg) as rt:
        assert rt.health()["active"]==1 and rt.store.unresolved(R)==1
        assert rt.review_cards(R)[0]["ack"] and rt.monitor.rooms[SRC,R].incident==ident
        assert rt.store.reference_state[R]=="cold" and rt.store.version==5
        assert send(rt,wire(2,2,t=66),8).incident_id==ident
    assert digest(snap)==pin
    shutil.copyfile(snap,tmp/"rollback")
    assert old("rollback")==ident
    return dict(source_unchanged=True,version=5,prior_reader_refused=True,wrong_authority_refused=True,
                bad_digest_refused=True,rollback_identity_equal=True,no_clobber=True,
                identical_rows={k:len(v) for k,v in old_rows.items()})

def child(path,case):
    assert path.name=="work" and path.parent.name.startswith("fg4-power-")
    assert path.parent.parent.resolve()==Path(tempfile.gettempdir()).resolve()
    assert (path.parent/"synthetic").is_file()
    from detection_engine import proof_store
    target,point=case.split("_")
    with RestartRuntime(config(path),KEYS) as rt:
        db=rt.store
        if target=="candidate":
            prefix(rt,4)
            q=5
        elif target=="guard":
            prefix(rt,5)
            q=6
        else:
            for q in range(1,16):
                send(rt,normal(q),q*2.1)
            assert len(rt.monitor.rooms[SRC,R].baseline.samples)==15
            q=16
        def cut():
            os._exit(80 if db.db.in_transaction else 81)
        if point=="reference":
            prev=proof_store.stage_reference
            def fail(*args):
                prev(*args)
                cut()
            proof_store.stage_reference=fail
        elif point=="seal":
            prev=db._save_recovery
            def fail(*args):
                prev(*args)
                cut()
            db._save_recovery=fail
        elif point=="published":
            db.promote=cut
        send(rt,normal(q),q*2.1)
        raise AssertionError("missing cut")

def cuts():
    result={}
    for target,q in (("candidate",5),("guard",6),("learned",16)):
        for point in ("reference","seal","published"):
            key=target+"_"+point
            with tempfile.TemporaryDirectory(prefix="fg4-power-") as d:
                p=Path(d)/"work"
                (p.parent/"synthetic").touch()
                code=subprocess.run([sys.executable,"-B",__file__,"child",str(p),key],timeout=40).returncode
                committed=point=="published"
                assert code==(81 if committed else 80),(key,code)
                with RestartRuntime(config(p),KEYS) as rt:
                    assert rt.gate.heads[R].seq==q-1+committed
                    state=rt.monitor.rooms[SRC,R]
                    assert rt.store.db.execute("PRAGMA integrity_check").fetchone()==("ok",)
                    assert state.baseline.ready==(target=="learned" and committed),key
                    assert bool(state.incident)==(target!="learned" and not(target=="guard" and committed))
                    mode=state.recovery.status()
                    assert mode==dict(candidate=("none","requalifying"),guard=("requalifying","continuity_guard"),
                                      learned=("none","none"))[target][committed]
                    result[key]=dict(exit=code,cursor=rt.gate.heads[R].seq,mode=mode,ready=state.baseline.ready)
    return result

if __name__=="__main__":
    if sys.argv[1]=="child":
        child(Path(sys.argv[2]),sys.argv[3])
    else:
        with tempfile.TemporaryDirectory(prefix="fg4-upgrade-") as tmp:
            upgrade=migrate(Path(tmp)/"detection-engine")
        finish("persistence",dict(migration=upgrade,cuts=cuts()))
