from dataclasses import replace
import json
import sys

import pytest

from detection_engine.delivery import Ack, encode, fingerprint
from detection_engine.reconcile import inspect, main, summary
from detection_engine.runtime import Runtime
from test_outbox_v2 import cfg, put


def test_dead_fence_and_conflict(tmp_path):
    config = cfg(tmp_path)
    with Runtime(config) as rt:
        for n in range(1, 10):
            put(rt, n, 4095 if n == 5 else 320)
        while True:
            row = rt.store.next_delivery(0)
            event = json.loads(row[1])
            opening = event["kind"] == "incident"
            rt.store.complete_delivery(row, Ack(row[0], not opening, False), 0)
            if opening:
                break
    path = config.database
    before = path.read_bytes(), path.stat().st_mtime_ns
    result = inspect(path)
    assert result["counts"]["dead"] == result["counts"]["blocked_incidents"] == 1
    assert result["counts"]["deferred"] > 0
    assert any(e["blocked_by"] == row[0] and e["action"] == "close" for e in result["events"])
    assert result["counts"]["conflicts"] == 0 and result["intervention"]
    assert result["oldest_outstanding_age_s"] >= 0
    assert "identical" in " ".join(summary(inspect(path, {row[0]: dict(body=row[1], checksum=row[2])})))
    event["payload"]["advisory"]["score"] = .125
    body = encode(event)
    receipt = {row[0]: dict(body=body, checksum=fingerprint(body))}
    assert inspect(path, receipt)["counts"]["conflicts"] == 1
    receipt[row[0]]["checksum"] = row[2]
    with pytest.raises(ValueError):
        inspect(path, receipt)
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("v2", [False, True])
def test_retry_cli(tmp_path, v2, monkeypatch, capsys):
    config = replace(cfg(tmp_path), continuity=v2)
    with Runtime(config) as rt:
        put(rt, 1)
        row = rt.store.next_delivery(0)
        rt.store.complete_delivery(row, Ack("wrong", True), 0)
    monkeypatch.setattr(sys, "argv", ["report", "--db", str(config.database), "--json"])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["version"] == 1 + v2 and report["counts"]["pending"]
    assert any(e["failed_attempts"] == 1 and e["stored_due"] for e in report["events"])
    assert (report["oldest_outstanding_age_s"] is None) == (not v2)
    assert "payload" not in str(report)


def test_missing_or_unsealed(tmp_path):
    path = cfg(tmp_path).database
    with pytest.raises(FileNotFoundError):
        inspect(path)
    assert not path.exists()
    with Runtime(cfg(tmp_path)) as rt:
        put(rt, 1)
        with pytest.raises(ValueError):
            inspect(path)
