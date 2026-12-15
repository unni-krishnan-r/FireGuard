"""Synthetic review experiments. No historical files or reserved predictions."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from detection_engine.advisory import Advisor, REVIEW_POLICIES
from detection_engine.contract import Source
from detection_engine import day2
from detection_engine.day2_metrics import choose, episodes, summarize
from detection_engine.day2_timing import inputs
from detection_engine.fusion import Health, Severity
from detection_engine.monitor import Monitor
from detection_engine.research import CFG
from detection_engine.runtime import Config, Runtime
from detection_engine.settings import Sensor
from detection_engine.stream import decode
from detection_engine.stress import DESIGN, FAMILIES, POSITIVE, scenario

SRC = Source("day2", True)
ROOM = "B5-F1-R1"


def reading(m, i, temp=25, gas=320, optical=1900, room=ROOM):
    raw = f"DATA,{room},{i},{temp:.1f},{55+i%2:.1f},{gas},{optical}\n"
    event, = decode(SRC, [raw.encode()])
    return m.observe(event, 2*i)


def predictor(value=.9):
    return SimpleNamespace(score=Mock(return_value=value), threshold=.25)


@pytest.mark.parametrize("policy", REVIEW_POLICIES)
@pytest.mark.parametrize("failure", [False, True])
def test_rail_override_with_and_without_support(policy, failure):
    m = Monitor(CFG)
    model = predictor(0)
    if failure:
        model.score.side_effect = ValueError("unavailable")
    advisor = Advisor(model, policy)
    key = SRC, ROOM
    for i, (t, reason) in enumerate([(25, "NO_USABLE_SUPPORT"), (51, "WITH_SUPPORT")]):
        snap = reading(m, i, temp=t, gas=4095)
        result = advisor.advise(key, snap)
        assert "CRITICAL_RAIL_" + reason in snap.reasons
        assert snap.health == Health.DEGRADED and snap.severity == Severity.CRITICAL
        assert not snap.learned and not snap.features[Sensor.GAS].usable
        assert result.hybrid_review and result.rule_review and not result.ml_review
        assert advisor.failures == int(failure)
    assert model.score.called
    assert (advisor.model is None) == failure


def test_onset_during_loss_and_qualified_recovery():
    m = Monitor(CFG)
    key = SRC, ROOM
    reading(m, 1)
    assert m.tick(*key, 18).severity == Severity.UNKNOWN
    # No measurements from the scripted onset at 8 until the first available row.
    start = reading(m, 10, temp=63, gas=-1, optical=-1)
    assert start.severity == Severity.CRITICAL and start.health == Health.DEGRADED
    offline = m.tick(*key, 40)
    assert offline.health == Health.OFFLINE and offline.incident_id == start.incident_id
    for i in range(21, 25):
        assert reading(m, i).incident_id == start.incident_id
    missing = reading(m, 25, temp=float("nan"), gas=-1, optical=-1)
    assert missing.health == Health.DEGRADED and missing.incident_id == start.incident_id
    for i in range(26, 29):
        assert reading(m, i).incident_id == start.incident_id
    closed = reading(m, 29)
    assert closed.transition.action == "close" and closed.severity == Severity.UNKNOWN


def test_conflict_and_single_channel_do_not_corroborate():
    m = Monitor(CFG)
    key = SRC, ROOM
    for i in range(16):
        s = reading(m, i, temp=25+i%2, gas=315+i%2, optical=1900+i%2)
        assert s.severity == Severity.UNKNOWN
    assert s.baseline_ready
    advisor = Advisor(predictor(), "corroborated")
    for i in range(16, 20):
        s = reading(m, i, gas=1050, optical=2450)
        result = advisor.advise(key, s)
        assert s.fusion.contributors == (Sensor.GAS,)
        assert "CONFLICTING_EVIDENCE" in s.reasons and not s.learned
        assert not result.hybrid_review
    assert result.ml_review and s.severity == Severity.WATCH and s.incident_id
    s = reading(m, 20, temp=50, gas=1050)
    advice = advisor.advise(key, s)
    assert advice.hybrid_review and not advice.rule_review
    assert s.severity == Severity.WATCH


@pytest.mark.parametrize("policy,count", [("persistent", 3), ("corroborated", 2)])
def test_streaks_are_room_local_and_reset(policy, count):
    m = Monitor(CFG)
    advisor = Advisor(predictor(), policy)

    def vote(i, room=ROOM):
        return advisor.advise((SRC, room), reading(m, i, temp=48, gas=940, room=room))

    assert not vote(1).hybrid_review
    assert not vote(1, "B5-F1-R2").hybrid_review
    assert not vote(5).hybrid_review
    second = vote(6)
    assert second.ml_review and second.hybrid_review == (count == 2)
    assert vote(7).hybrid_review
    assert not vote(6, "B5-F1-R2").hybrid_review


def test_persistent_single_channel_is_three_votes():
    m = Monitor(CFG)
    advisor = Advisor(predictor(), "persistent")
    votes = [advisor.advise((SRC, ROOM), reading(m, i, temp=48)) for i in range(5)]
    assert [v.hybrid_review for v in votes] == [False, False, True, True, True]
    assert not any(v.rule_review for v in votes)


def test_invalidity_resets_pending_votes_without_clearing_watch():
    m = Monitor(CFG)
    advisor = Advisor(predictor(), "persistent")
    key = SRC, ROOM
    for i in range(3):
        snap = reading(m, i, temp=50)
        vote = advisor.advise(key, snap)
    assert vote.hybrid_review and snap.severity == Severity.WATCH
    invalid = reading(m, 3, temp=50, optical=4500)
    assert invalid.health == Health.DEGRADED and invalid.incident_id == snap.incident_id
    assert advisor.advise(key, invalid).score is None
    renewed = [advisor.advise(key, reading(m, i, temp=50)) for i in range(4, 7)]
    assert [a.hybrid_review for a in renewed] == [False, False, True]


def test_final_requires_unchanged_selection_and_is_write_once(tmp_path, monkeypatch):
    # Stub both prediction and input. This test must never open a reserved stream.
    data = tmp_path/"data"
    data.mkdir()
    (data/"manifest.json").write_text("{}")
    monkeypatch.setattr(day2, "load", lambda *_: predictor())
    reads = []
    monkeypatch.setattr(day2, "read", lambda _, s: reads.append(s))
    arm = dict(lost_vs_original=[], nuisance=2, duplicates=0,
               delay_s=dict(p50=2, p95=4), detected=1, events=1)
    monkeypatch.setattr(day2, "summarize", lambda *args: dict(arms=dict(
        original=arm, corroborated=arm, persistent=dict(arm, nuisance=1))))
    day2.evaluate(tmp_path, None)
    assert reads == ["development", "validation"]
    lock = tmp_path/"selection.json"
    saved = lock.read_bytes()
    lock.write_text(json.dumps(dict(json.loads(saved), selected="corroborated")))
    with pytest.raises(ValueError, match="inconsistent"):
        day2.evaluate(tmp_path, None, final=True)
    assert len(reads) == 2
    lock.write_bytes(saved)
    day2.evaluate(tmp_path, None, final=True)
    with pytest.raises(FileExistsError):
        day2.evaluate(tmp_path, None, final=True)
    assert reads == ["development", "validation", "final", "shift"]


def test_edge_accounting():
    nuisance, matched = episodes([[2, 6], [8, 11]], [0, 2, 3, 4, 6, 9, 12],
                                 [0, 1, 0, 1, 1, 1, 0], 13)
    assert nuisance == []
    assert matched[0]["duplicates"] == 1 and matched[0]["delay_s"] == 0
    assert matched[0]["active_at_stop"] and matched[0]["recovery_s"] is None
    assert matched[1]["delay_s"] is None and matched[1]["overlap"] and matched[1]["preactive"]
    assert matched[1]["recovery_s"] == 1
    assert episodes([[2, 4]], [0, 4], [0, 1], 6)[0] == [4]


def test_selection_rejects_new_miss_even_with_lower_cost():
    ref = dict(lost_vs_original=[], nuisance=10, duplicates=1, delay_s=dict(p50=5, p95=15))
    arms = dict(original=ref, persistent=dict(ref, nuisance=6),
                corroborated=dict(ref, nuisance=1, lost_vs_original=["x"]))
    results = dict(validation={"arms": arms}, development={"arms": deepcopy(arms)})
    assert choose(results)[0] == "persistent"
    results["development"]["arms"]["persistent"]["delay_s"] = dict(p50=5, p95=21)
    assert choose(results)[0] == "original"


def test_reproducible_stress_and_reserved_blocks():
    blocks = [set(range(start, start+reps*len(FAMILIES))) for start, _, reps in DESIGN.values()]
    assert len(set.union(*blocks)) == sum(map(len, blocks))
    for i, family in enumerate(FAMILIES):
        run = scenario("development", i)
        assert run == scenario("development", i)
        assert bool(run["events"]) == (family in POSITIVE)
        assert all(a < b for a, b in run["events"])
        assert all(a[0] < b[0] for a, b in zip(run["rows"], run["rows"][1:]))


@pytest.mark.parametrize("policy", REVIEW_POLICIES)
def test_streaming_matches_paired_replay(monkeypatch, policy):
    model = predictor()
    monkeypatch.setattr("detection_engine.runtime.load", lambda *_: model)
    config = Config(mode="hybrid", review_policy=policy, settings=CFG, model=Path("stub"))
    runs = [scenario("development", FAMILIES.index(f))
            for f in ("onset_outage", "mixed_nuisance", "invalid", "recurrent")]
    matrix = np.zeros((2, 2), dtype=int)
    with Runtime(config) as rt:
        for run in runs:
            for item in inputs(run):
                result = rt.process(item)
                if item.event:
                    truth = int(any(a <= item.at < b for a, b in run["events"]))
                    matrix[truth, int(result[1].hybrid_review)] += 1
    report = summarize(runs, model, REVIEW_POLICIES)
    assert report["arms"][policy]["records"]["matrix"] == matrix.tolist()
    assert rt.counts["open"] == report["monitor"]["open"]
    assert rt.counts["close"] == report["monitor"]["close"]
