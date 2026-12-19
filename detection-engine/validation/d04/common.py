"""Isolated validation of an immutable, local FireGuard checkout."""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import psutil

ENGINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ENGINE / "src"))
BASE = "ad3e38d1271edcb1948c21ce05b73db69f27c48d"
PIN = "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"
MODEL = ENGINE / "generated/lab/fit/forest.model.json"
SOURCE = "synthetic:d04-validation"
ROOMS = tuple(f"B41-F1-R{i}" for i in range(1, 4))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summary(xs):
    """Linear interpolation at (n-1)*p, all quantiles conditional on observation."""
    values = sorted(xs)
    if not values:
        return {"n": 0}

    def q(p):
        j = p * (len(values)-1)
        a = math.floor(j)
        return round(values[a] + (j-a)*(values[math.ceil(j)]-values[a]), 5)
    return dict(n=len(xs), p50=q(.5), p95=q(.95), p99=q(.99), maximum=q(1))


def start():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ENGINE, text=True).strip()
    if commit != BASE:
        raise ValueError("Use the stated starting checkpoint")
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "src", "../src", "../firmware",
                    "../firestore.operational.rules", "../package-lock.json"], cwd=ENGINE, check=True)
    if digest(MODEL) != PIN:
        raise ValueError("Approved model required")
    return dict(commit=commit, python=platform.python_version(), os=platform.platform(),
                psutil=psutil.__version__, logical_cpus=os.cpu_count(),
                ram_mib=round(psutil.virtual_memory().total/2**20),
                model_sha256=PIN, synthetic=True, t0=time.perf_counter(), cpu0=time.process_time())


def finish(env, name, data):
    env["wall_s"] = round(time.perf_counter()-env.pop("t0"), 4)
    env["parent_cpu_s"] = round(time.process_time()-env.pop("cpu0"), 4)
    env["parent_peak_mib"] = peak()
    dest = Path(sys.argv[1]) / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf8") as f:
        json.dump(dict(environment=env, **data), f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    print(dest.name, env, flush=True)


def peak():
    info = psutil.Process().memory_info()
    return round(getattr(info, "peak_wset", info.rss)/2**20, 2)
