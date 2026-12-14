from dataclasses import asdict, replace
from pathlib import Path
import csv
import hashlib
import json
import sys

import pytest

from detection_engine.__main__ import main
from detection_engine.contract import Source, Kind
from detection_engine.monitor import Monitor
from detection_engine.pipeline import execute, replay, run_to_path
from detection_engine.scenarios import Plan, PROVENANCE, SCENARIOS, export, samples
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import ingest

ROOM = "B1-F1-R101"
PLAN = Plan(((ROOM, "fire"),), cycles=112)
CFG = Settings(polarity=Polarity.FALLING)


def test_reproducible_and_independent_rooms():
    plan = replace(PLAN, jitter=1.1)
    first = list(samples(plan))
    assert first == list(samples(plan))
    assert all(a.acquisition_s < b.acquisition_s for a, b in zip(first, first[1:]))
    different = list(samples(replace(plan, seed=11)))
    assert [r.raw for r in different] != [r.raw for r in first]
    assert [r.label for r in different] == [r.label for r in first]
    two = replace(plan, assignments=(("B1-F2-R1", "noise"), *plan.assignments))
    assert [s.raw for s in samples(two) if s.room == ROOM] == [s.raw for s in first]


def test_truth_is_not_detection():
    # Same ground truth even when the scripted excursion is much too small to alert.
    weak = replace(PLAN, strength=0.001)
    assert [r.label for r in samples(weak)] == [r.label for r in samples(PLAN)]
    assert execute(weak)["transitions"].get("open", 0) == 0
    assert execute(PLAN)["transitions"]["open"] == 1
    assert sum(s.label == "fire" for s in samples(weak)) == PLAN.stop - PLAN.start


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_all_scenarios_round_trip(scenario):
    plan = Plan(((ROOM, scenario),))
    data = list(samples(plan))
    assert all(s.provenance == PROVENANCE and s.room == ROOM for s in data)
    assert len({s.scenario_id for s in data}) == 1
    assert any(s.label == scenario for s in data)
    assert all(s.label == "normal" or s.start_s <= s.acquisition_s < s.stop_s for s in data)
    assert data[-1].label == "normal" and data[-1].delivered
    wire = [s.raw.encode("ascii") for s in data if s.delivered]
    assert all(e.kind == Kind.ACCEPTED for e in ingest(Source("fixture", True), wire))
    result = execute(plan)
    assert result["processed"] == len(wire)
    if scenario == "warmup":
        assert data[299].raw.split(",")[5] == "-1"
        assert int(data[300].raw.split(",")[5]) >= 0
    elif scenario == "loss":
        assert result["delivered"] == plan.cycles - plan.stop + plan.start
        assert result["health"]["RECOVERING"] == 1
    elif scenario in ("normal", "drift", "steam", "unavailable", "stuck"):
        assert result["transitions"].get("open", 0) == 0
    elif scenario in ("fire", "fire_outage"):
        assert result["severity"]["CRITICAL"] > 0
        assert result["transitions"]["open"] == result["transitions"]["close"] == 1


def test_dataset_exports(tmp_path):
    plan = replace(PLAN, assignments=((ROOM, "loss"), ("B1-F2-R1", "steam")))
    a, b = tmp_path / "a", tmp_path / "b"
    m = export(plan, a)
    export(plan, b)
    assert m["scheduled"] == 224 and m["delivered"] == 182
    for name in [*m["files"], "manifest.json"]:
        raw = (a / name).read_bytes()
        assert raw == (b / name).read_bytes()
        if name != "manifest.json":
            assert hashlib.sha256(raw).hexdigest() == m["files"][name]["sha256"]
    with (a / "samples.csv").open(newline="", encoding="utf8") as f:
        csv_rows = list(csv.DictReader(f))
    rows = list(map(json.loads, (a / "samples.jsonl").read_text().splitlines()))
    assert [r["raw"] for r in csv_rows] == [r["raw"] for r in rows]
    assert (a / "gateway.csv").read_bytes() == "".join(
        r["raw"] for r in rows if r["delivered"]).encode()
    with pytest.raises(FileExistsError):
        export(plan, a)


def test_fire_outage_events_deterministic_and_isolated(tmp_path):
    plan = replace(PLAN, assignments=((ROOM, "fire_outage"), ("B1-F1-R102", "normal")))
    path = tmp_path / "alerts.jsonl"
    run_to_path(plan, path)
    run_to_path(plan, tmp_path / "repeat.jsonl")
    assert path.read_bytes() == (tmp_path / "repeat.jsonl").read_bytes()
    events = [json.loads(s) for s in path.read_text().splitlines()]
    assert len(set(e["transition_id"] for e in events)) == len(events)
    incident = [e for e in events if e["incident_id"]]
    assert {e["room"] for e in incident} == {ROOM}
    assert len(set(e["incident_id"] for e in incident)) == 1
    assert [e["action"] for e in incident if e["action"] != "health"] == [
        "open", "escalate", "close"]
    assert [e["health"] for e in incident if e["action"] == "health"] == [
        "STALE", "OFFLINE", "RECOVERING", "HEALTHY"]
    assert all(e["severity"] == "CRITICAL" for e in incident[1:-1])
    assert incident[0]["evidence"] and incident[0]["config_version"]
    assert all(e["source"]["synthetic"] for e in events)
    with pytest.raises(FileExistsError):
        run_to_path(plan, path)


def test_fire_event_does_not_leak_future_data():
    short = list(replay(PLAN, Monitor(CFG)))
    longer = list(replay(replace(PLAN, cycles=200), Monitor(CFG)))
    # Run identifiers differ, but identical prefixes have identical channel features.
    assert [s.snapshot.features for s in short] == [s.snapshot.features for s in longer[:len(short)]]


@pytest.mark.parametrize("changes", [
    {"interval": 0}, {"jitter": 2}, {"stop": 999}, {"strength": 0},
    {"assignments": ((ROOM, "other"),)}, {"assignments": PLAN.assignments * 2},
])
def test_invalid_plans(changes):
    with pytest.raises(ValueError):
        replace(PLAN, **changes)


@pytest.mark.parametrize("command", ["dataset", "run", "stress"])
def test_cli(command, monkeypatch, capsys, tmp_path):
    output = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["demo", command, "--scenarios", "fire", "normal",
                                     "--cycles", "110", "--output", str(output)])
    main()
    summary = json.loads(capsys.readouterr().out)
    assert summary["scheduled"] == summary["delivered"] == 220
    assert output.exists()


def test_representative_schedule_fixture():
    plan = Plan(((ROOM, "fire_outage"),), cycles=10, start=1, stop=9)
    path = Path(__file__).parent / "fixtures" / "scheduled.jsonl"
    expected = [json.loads(row) for row in path.read_text(encoding="utf8").splitlines()]
    assert [asdict(s) for s in samples(plan) if s.tick in (0, 4, 7, 9)] == expected
