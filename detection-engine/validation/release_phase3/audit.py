"""Check provenance, transport totals, serial enrollment and queue accounting."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from common import HERE, ROOT, SRC, KEYS, ROOMS, RestartRuntime, config, finish
from support import MODEL, PIN
from independent import predict
from detection_engine.runtime import serial_inputs


def identity():
    prior=old=0
    edits=[]
    manifest=HERE.parent/"restart_phase2"/"baseline.sha256"
    assert sha256(manifest.read_bytes()).hexdigest()=="e40002e89f3b6687fc12d157353af41dbc165c56f1735660caca8c908740b425"
    originals=set(manifest.read_text().splitlines())
    names=[]
    for line in (HERE/"entry.sha256").read_text().splitlines():
        digest,file=line.split("  ",1)
        names.append(file)
        now=sha256((ROOT/file).read_bytes()).hexdigest()
        if line in originals:
            assert digest==now
            old+=1
        elif "/restart_phase2/" in file:
            prior+=1
            assert digest==now
        elif digest!=now:
            edits.append(file)
    assert len(names)==len(set(names))==125 and old==45 and prior==51
    assert sha256(MODEL.read_bytes()).hexdigest()==PIN
    assert not any(x.endswith(("/fusion.py","/settings.py","/advisory.py","/monitor.py")) for x in edits)
    return dict(historical=old,phase2=prior,model=PIN,entry_deltas=edits)


def compare(folder):
    def read(file):
        return json.loads(file.read_bytes())
    old=HERE.parent/"restart_phase2"/"results"/"final"
    history=folder/"history"
    transport=read(history/"transport.json")
    for key in ("input_hashes","total","phase1_schedules","new_schedules"):
        assert read(old/"transport.json")[key]==transport[key]
    counts=read(history/"replay.json")["counts"]
    assert counts==read(old.parent/"proof_replay"/"replay.json")["counts"]
    assert {k:v for k,v in counts.items() if k!="historical_proof_rejections"}==read(old/"replay.json")["counts"]
    for file,key in (("scenarios","original"),("scenarios","first_loss"),
                     ("scenarios","partition"),("scenarios","storms"),("scenarios","stuck"),("crashes","cuts")):
        assert read(old/(file+".json"))[key]==read(history/(file+".json"))[key]
    totals=Counter()
    for i in range(transport["seeds"]):
        expected,_=predict(transport["first_seed"]+i)
        totals.update(expected)
    assert all(transport["total"][k]==v for k,v in totals.items())
    return dict(checked_predictions=totals,phase2_totals_equal=True,
                extra_counter_vs_early_replay=counts["historical_proof_rejections"])


def serial_case(path):
    class Device:
        is_open=True
        in_waiting=100
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def read(self,size):
            self.is_open=False
            return b"DATA,B99-F1-R9,1,66.0,52.0,300,1800\n"
    cfg=config(path/"serial")
    cfg=replace(cfg,settings=replace(cfg.settings,capacity=128),retries=0)
    with RestartRuntime(cfg,KEYS) as rt:
        watched=set()
        for x in serial_inputs(cfg,"injected",SRC,ROOMS,opener=lambda **kw:Device(),outbound=rt.requests):
            if x.silent_room:
                watched.add(x.silent_room)
            rt.process(x)
        assert watched==set(ROOMS) and rt.counts["registration_rejected"]==1
        return dict(rooms=len(watched),unregistered_rejected=1)


def queues():
    # Burst model with no draining during the burst. These are not RTOS measurements.
    rows={}
    for size in (4,20):
        row=Counter()
        for start in range(size+1):
            for burst in range(65):
                accepted=min(size-start,burst)
                drops=burst-accepted
                assert 0<=drops<=burst and start+accepted<=size
                row["cases"]+=1
                row["overflow"]+=drops>0
        rows[size]=row
    return rows


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-audit-") as folder:
        finish("audit",dict(identity=identity(),comparison=compare(Path(sys.argv[1])),
                            serial=serial_case(Path(folder)),queue_model=queues()))
