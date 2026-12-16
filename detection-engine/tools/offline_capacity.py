"""Batch E. Synthetic inputs only. Fresh temp databases, no serial port or network."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import psutil

from detection_engine.contract import Source
from detection_engine.delivery import MockBackend, encode, fingerprint
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.settings import Polarity, Settings
from detection_engine.stream import decode
from runtime_bench import sizes


SOURCE = Source("batch-e-synthetic", True)
LIMITS = (10000, 25000, 50000, 75000)


def sample(profile, room, tick):
    # Small deterministic variation avoids converting normal operation into stuck sensors.
    n = tick % 3
    gas = 320 + n
    missing = False
    if profile == "mixed":
        missing = 120 <= tick < 125 or 4000 <= tick < 4006
        if 600 <= tick < 605:
            gas = 910 + n
        if 605 <= tick < 610 or 2695 <= tick < 2705 or tick == 5399:
            gas = 4095
    elif profile == "churn":
        missing = tick % 2700 >= 30 and tick % 2 == 1
    fields = "nan,nan,-1,-1" if missing else f"25.{n},55.{n},{gas},{1850+n}"
    raw = f"DATA,B1-F1-R{room},{tick+1},{fields}\n".encode("ascii")
    event, = decode(SOURCE, [raw])
    assert event.reading is not None
    return Input(SOURCE, float(2*tick), event)


def audit(rt):
    digest = hashlib.sha256()
    kinds, actions = Counter(), Counter()
    db = rt.store.db
    for key, body, checksum in db.execute("SELECT id,body,checksum FROM pending ORDER BY rowid"):
        msg = json.loads(body)
        assert msg["idempotency_key"] == key and checksum == fingerprint(body)
        assert encode(msg) == body
        digest.update(encode([key, body, checksum]).encode())
        kinds[msg["kind"]] += 1
        if msg["kind"] == "incident":
            actions[msg["payload"]["action"]] += 1
    incidents = {room: [s.incident, s.severity.value] for (_, room), s in rt.monitor.rooms.items()
                 if s.incident}
    return dict(digest=digest.hexdigest(), kinds=kinds, actions=actions,
                active=incidents, **rt.store.counts())


def segment(folder, profile, rooms, limit, phase):
    db = folder / "state.sqlite"
    cfg = Config(database=db, telemetry_every=1, outbox_limit=limit,
                 settings=Settings(polarity=Polarity.FALLING))
    proc = psutil.Process()
    step = int(phase)
    start = perf_counter()
    with Runtime(cfg) as rt:
        restore_s = perf_counter() - start
        initial = sizes(db)
        before = audit(rt)
        if step:
            assert before == json.loads((folder / "snapshot.json").read_text())
        count = attempts = generated = 0
        peak_wal = initial["-wal"]
        failed = None
        commit = rt.store.commit

        def track(monitor, key, msgs):
            nonlocal generated
            generated += len(msgs)
            commit(monitor, key, msgs)

        rt.store.commit = track
        start = perf_counter()
        for tick in range(step*2700, (step+1)*2700):
            for room in range(1, rooms+1):
                item = sample(profile, room, tick)
                attempts += 1
                try:
                    rt.process(item)
                except OverflowError:
                    assert rt.failure == "outbox_capacity"
                    failed = dict(second=tick*2, room=room, sequence=tick+1)
                    break
                count += 1
                if count % 100 == 0:
                    peak_wal = max(peak_wal, sizes(db)["-wal"])
            if failed:
                break
        elapsed = perf_counter() - start
        end = sizes(db)
        after = audit(rt)
        assert after["pending"] - before["pending"] == rt.counts["envelopes"]
        assert after["kinds"]["telemetry"] - before["kinds"].get("telemetry", 0) == count
        assert rt.counts["commits"] == count and not after["dead"]
        if failed:
            # The failed runtime has speculative state. Only the persisted prefix counts.
            after["active"] = {}
            for body, in rt.store.db.execute("SELECT body FROM rooms"):
                data = json.loads(body)
                if data["incident"]:
                    after["active"][data["key"][2]] = [data["incident"], data["severity"]]
        elif profile == "mixed":
            assert len(after["active"]) == rooms
            assert all(pair[1] == "CRITICAL" for pair in after["active"].values())
        else:
            assert not after["active"]
    (folder / "snapshot.json").write_text(json.dumps(after))
    return dict(attempted=attempts, committed=count, generated=generated, failed=failed,
                restore_s=restore_s, process_s=elapsed, initial=initial, before_close=end,
                closed=sizes(db), wal_peak=max(peak_wal, end["-wal"]),
                peak_wset=getattr(proc.memory_info(), "peak_wset", None), snapshot=after)


def verify(folder, profile, rooms, limit):
    db = folder / "state.sqlite"
    cfg = Config(database=db, telemetry_every=1, outbox_limit=limit,
                 settings=Settings(polarity=Polarity.FALLING))
    start = perf_counter()
    with Runtime(cfg) as rt:
        restored = perf_counter() - start
        state = audit(rt)
        assert state == json.loads((folder / "snapshot.json").read_text())
        result = dict(reopen_s=restored, integrity=True)
        if rooms == 3 and limit == 75000 and profile in ("mixed", "churn"):
            receiver = MockBackend(failures=1)
            start = perf_counter()
            assert rt.store.deliver(receiver, now=0) == 0
            assert rt.store.deliver(receiver, now=0.5) == 0
            total = batches = 0
            while total < state["pending"]:
                sent = rt.store.deliver(receiver, now=1+batches, budget=64)
                assert sent
                total += sent
                batches += 1
            seconds = perf_counter()-start
            assert total == len(receiver.received) == state["pending"]
            digest = hashlib.sha256()
            for key, msg in receiver.received.items():
                body = encode(msg)
                digest.update(encode([key, body, fingerprint(body)]).encode())
            assert digest.hexdigest() == state["digest"]
            assert rt.store.counts() == {"pending": 0, "dead": 0}
            result.update(delivered=total, batches=batches, drain_s=seconds,
                          drain_peak_wset=getattr(psutil.Process().memory_info(), "peak_wset", None))
    if "delivered" in result:
        with Runtime(cfg) as check:
            recovered = audit(check)
            assert not recovered["dead"] and not recovered["pending"]
            assert recovered["active"] == state["active"]
    return result


def case(args):
    out, profile, rooms, limit = args
    target = out / f"{profile}-{rooms}-{limit}.json"
    start = perf_counter()
    with TemporaryDirectory(dir=out) as tmp:
        def child(phase):
            cmd = [sys.executable, "-B", __file__, tmp, "--child", profile,
                   str(rooms), str(limit), phase]
            return json.loads(subprocess.check_output(cmd, text=True))

        parts = [child("0")]
        if not parts[0]["failed"]:
            parts.append(child("1"))
        recovery = child("verify")
        result = dict(profile=profile, rooms=rooms, limit=limit, parts=parts,
                      recovery=recovery, wall_s=perf_counter()-start)
        with target.open("x") as f:
            json.dump(result, f, indent=2)
        print(target.name, parts[-1]["snapshot"]["pending"], round(result["wall_s"], 2), flush=True)


def main():
    if not __debug__:
        raise RuntimeError("verification requires Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--child", nargs=4)
    args = parser.parse_args()
    if args.child:
        profile, rooms, limit, phase = args.child
        params = (args.folder, profile, int(rooms), int(limit))
        print(json.dumps(verify(*params) if phase == "verify" else segment(*params, phase)))
        return
    args.folder.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    cases = [(args.folder, p, r, n) for p in ("mixed", "normal")
             for r in (1, 2, 3) for n in LIMITS]
    cases += [(args.folder, "churn", 3, n) for n in LIMITS]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(case, cases))
    complete = {}
    for path in args.folder.glob("*.json"):
        record = json.loads(path.read_text())
        last = record["parts"][-1]
        if not last["failed"]:
            assert sum(p["committed"] for p in record["parts"]) == record["rooms"]*5400
            key = record["profile"], record["rooms"]
            digest = last["snapshot"]["digest"]
            assert complete.setdefault(key, digest) == digest
    assert len(complete) == 7
    print(platform.python_version(), sqlite3.sqlite_version, psutil.__version__,
          "total seconds", round(perf_counter()-start, 2))


if __name__ == "__main__":
    main()
