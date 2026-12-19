"""Read-only inputs for offline FG3 validation. All outputs are exclusively created."""
from pathlib import Path
import hashlib
import json
import logging
import os
import platform
import sys
import time

import psutil

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1]
ROOT = ENGINE.parent
A = HERE.parent/"restart_phase1"
sys.path[:0] = [str(ENGINE/"src"),str(ENGINE/"tests"),str(A)]
from test_restart import BIND, KEYS, MAX, R, ROOMS, SRC, config, item, reply, send, tick, wire
from detection_engine.restart import RestartRuntime

MODEL = ENGINE/"generated/lab/fit/forest.model.json"
PIN = "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"
logging.disable(logging.CRITICAL)
start = time.perf_counter()
cpu = time.process_time()


def verify():
    if not __debug__:
        raise RuntimeError("require assertions")
    originals = (HERE/"baseline.sha256").read_text().splitlines()
    assert len(originals)==45
    for row in originals:
        digest, name = row.split("  ",1)
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    assert hashlib.sha256(MODEL.read_bytes()).hexdigest()==PIN


def peak():
    mem = psutil.Process().memory_info()
    return round(getattr(mem,"peak_wset",mem.rss)/2**20,2)


def finish(name, data):
    verify()
    env = dict(python=platform.python_version(),platform=platform.platform(),cores=os.cpu_count(),
               wall_s=round(time.perf_counter()-start,4),cpu_s=round(time.process_time()-cpu,4),
               peak_mib=peak(),preserved=45,synthetic=True)
    dest = Path(sys.argv[1])/(name+".json")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open("x",encoding="utf8") as f:
        json.dump(dict(environment=env,**data),f,sort_keys=True,allow_nan=False,indent=2)
    print(name,env,flush=True)


verify()
