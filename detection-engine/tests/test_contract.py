import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from detection_engine.contract import Kind, Quality, Source
from detection_engine.stream import ingest

SRC = Source("fixture", True)
PATH = Path(__file__).parent / "fixtures" / "telemetry.jsonl"
CASES = [json.loads(s) for s in PATH.read_text(encoding="utf8").splitlines()]


def test_catalog():
    assert [c["id"] for c in CASES] == [f"TEL-F{i:02}" for i in range(1, 23)]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_supplement(case):
    data = case["input"].encode("ascii")
    events = list(ingest(SRC, [bytes([b]) for b in data]))
    outcomes = [e.continuity if e.kind == Kind.ACCEPTED else
                f"{e.kind}:{e.reason}".rstrip(":") for e in events]
    assert outcomes == case["expected"]
    assert sum(m.quality == Quality.UNAVAILABLE for e in events if e.reading
               for m in e.reading.measurements) == case["unavailable"]
    if case["id"] == "TEL-F07":
        assert events[-1].gap == 2


def record(fields):
    return next(ingest(SRC, [f"DATA,{fields}\n".encode()]))


@pytest.mark.parametrize("fields", [
    "B1-F1-R101,0,-40.0,0.0,0,4095",
    "B123-F123-R1234,4294967295,80.0,100.0,4095,0",
])
def test_boundaries(fields):
    before = datetime.now(UTC)
    event = record(fields)
    assert event.kind == Kind.ACCEPTED
    r = event.reading
    assert before <= r.received_utc <= datetime.now(UTC)
    assert r.received_utc.tzinfo is UTC and r.source == SRC
    assert r.device_id is r.gateway_id is r.boot_id is r.uptime_ms is r.acquired_utc is None
    assert all(m.quality == Quality.VALID for m in r.measurements)
    assert {r.mq2_adc.value, r.flame_adc.value} == {0, 4095}


@pytest.mark.parametrize("fields", [
    "B1-F1-R1,-1,20.0,40.0,0,0",
    "B1-F1-R1,4294967296,20.0,40.0,0,0",
    "B123-F123-R12345,1,20.0,40.0,0,0",
    "b1-F1-R1,1,20.0,40.0,0,0",
    "B1-F1-R1,1,80.1,40.0,0,0",
    "B1-F1-R1,1,-40.1,40.0,0,0",
    "B1-F1-R1,1,20.0,100.1,0,0",
    "B1-F1-R1,1,20.0,-0.1,0,0",
    "B1-F1-R1,1,+Infinity,-INF,0,0",
    "B1-F1-R1,1,20.0,40.0,-2,4096",
])
def test_invalid(fields):
    e = record(fields)
    assert e.kind == Kind.INVALID
    assert not e.continuity
    if e.reading:
        assert any(m.quality == Quality.INVALID and m.value is None
                   for m in e.reading.measurements)


@pytest.mark.parametrize("token", ["", "1.0", " 1", "1 ", "1_2", "+1", "1e3", "NaN"])
def test_adc_grammar(token):
    assert record(f"B1-F1-R1,1,0.0,0.0,{token},1").kind == Kind.MALFORMED


def test_missing_values():
    e = record("B1-F1-R1,1,NaN,0.0,-1,0")
    assert e.reason == "asymmetric_dht"
    assert [m.value for m in e.reading.measurements] == [None, 0.0, None, 0]
    assert e.reading.temperature_c.quality == Quality.UNAVAILABLE
    assert e.reading.mq2_adc.quality == Quality.UNAVAILABLE
    assert record("B1-F1-R1,1,-1.0,0.0,0,0").reading.temperature_c.value == -1
