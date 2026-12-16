"""v2 Gateway through the live command with an injected finite serial fixture."""
from copy import copy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import time

import pytest

from detection_engine import gateway
from detection_engine.checkpoint import migrate, restore
from detection_engine.contract import Source
from detection_engine.delivery import encode, envelopes, fingerprint
from detection_engine.runtime import Runtime
from detection_engine.stream import decode
from test_gateway_capacity import script

SRC = Source("mock-serial:demo", True)


def args(path, limit):
    options = ["--demo-preset"] if limit == 75000 else ["--telemetry-every", "1", "--duration", "10800"]
    return gateway.arguments(["live", "--continuity", "--db", str(path), "--port", "MOCK",
                              "--room", "B1-F1-R1", "--room", "B1-F1-R2", "--room", "B1-F1-R3",
                              "--optical", "falling", "--origin", str(limit*2),
                              "--monitor-seconds", "0", *options])


def seed(cfg, limit):
    # One bulk synthetic v1 backlog with the original serializer and final sequence.
    with Runtime(replace(cfg, continuity=False)) as rt:
        event, = decode(SRC, [f"DATA,B1-F1-R1,{limit},25.0,55.0,320,1850\n".encode()])
        key = SRC, event.reading.room
        snap = rt.monitor.observe(event, 2.*(limit-1))
        advice = rt.advisor.advise(key, snap)
        state = copy(rt.monitor.rooms[key])

        def backlog():
            for i in range(1, limit+1):
                state.clock = 2.*(i-1)
                yield next(envelopes(state, snap, replace(event.reading, seq=i), advice, None, True))

        rt.store.commit(rt.monitor, key, backlog())
        assert rt.store.counts()["pending"] == limit
        return audit(rt, limit)


def audit(rt, limit):
    prefix = sha256()
    all_rows = sha256()
    telemetry = 0
    for i, row in enumerate(rt.store.db.execute(
            "SELECT id,body,checksum FROM pending ORDER BY rowid")):
        key, body, checksum = row
        msg = json.loads(body)
        assert fingerprint(body) == checksum and msg["idempotency_key"] == key
        if i < limit:
            prefix.update(encode(row).encode())
        else:
            telemetry += msg["kind"] == "telemetry"
        all_rows.update(encode(row).encode())
    return prefix.hexdigest(), all_rows.hexdigest(), telemetry


@pytest.mark.parametrize("churn,limit", [(False, 75000), (True, 10000)])
def test_v2_full_gateway(tmp_path, churn, limit):
    path = tmp_path / "v1.sqlite"
    a = args(path, limit)
    cfg = gateway.configuration(a, "falling")
    assert cfg.outbox_limit == limit
    original = seed(cfg, limit)
    size = path.stat().st_size
    backup = tmp_path / "backup.sqlite"
    started = time.monotonic()
    expected = migrate(path, backup, cfg.settings)
    upgraded = path.stat().st_size
    migration = time.monotonic()-started
    restored = tmp_path / "restored.sqlite"
    restore(backup, restored, expected)
    with Runtime(replace(cfg, database=restored, continuity=False)) as rt:
        assert audit(rt, limit) == original
    peak = 0

    def shifted():
        nonlocal peak
        for tick, line in script(churn):
            if tick % 200 == 0:
                wal = Path(str(path)+"-wal")
                if wal.exists():
                    peak = max(peak, wal.stat().st_size)
            seq = tick//2+1
            yield tick, line.replace(f"B1-F1-R1,{seq},".encode(),
                                     f"B1-F1-R1,{limit+seq},".encode())

    mock = gateway.MockSerial()
    mock.scripts = iter([shifted()])
    started = time.monotonic()
    result = gateway.capture(a, mock=mock)
    elapsed = time.monotonic()-started
    assert result["counters"]["processed"] == 16200
    assert result["pending"] == limit and result["dead"] == 0
    assert result["deferred"] == result["counters"]["envelopes"]
    assert result["deferred_telemetry"] == 16200
    assert result["sync_degraded"] and result["oldest_outstanding_age_s"] > 0
    assert result["capacity"]["available_disk_bytes"] > 0
    assert "synchronization_deferred" in result["capacity"]["warnings"]
    assert result["active"] == (0 if churn else 3)
    print(dict(limit=limit, v1_bytes=size, migrated_bytes=upgraded, final_bytes=path.stat().st_size,
               sampled_wal=peak, migration_s=round(migration,3), capture_s=round(elapsed,3),
               deferred=result["deferred"], active=result["active"]))
    with Runtime(cfg) as rt:
        before = audit(rt, limit)
        assert before[0] == original[0] and before[2] == 16200
        assert rt.health()["active"] == result["active"]
        assert rt.health()["outstanding"] == limit + result["deferred"]
        # Verify every ACK against its original serialized row without a RAM mirror.
        from detection_engine.delivery import Ack
        received = 0

        class Sink:
            def send(self, msg):
                nonlocal received
                key = msg["idempotency_key"]
                row = rt.store.db.execute("SELECT body,checksum,deferred FROM pending WHERE id=?",
                                          (key,)).fetchone()
                assert row == (encode(msg), fingerprint(encode(msg)), 0)
                received += 1
                return Ack(key, True)

        start = time.monotonic()
        sink = Sink()
        while rt.store.counts()["pending"] or rt.store.counts()["deferred"]:
            assert rt.store.deliver(sink, budget=64) > 0
        assert received == result["outstanding"] and not rt.health()["dead"]
        print("mock receipts", received, "seconds", round(time.monotonic()-start, 3))
    with Runtime(cfg) as rt:
        assert rt.health()["outstanding"] == 0 and rt.health()["active"] == result["active"]
