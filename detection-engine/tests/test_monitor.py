from dataclasses import replace
import pytest

from detection_engine.contract import MOD, Quality, Source
from detection_engine.fusion import Health, Severity
from detection_engine.monitor import Monitor
from detection_engine.settings import Polarity, Sensor, Settings
from detection_engine.stream import decode

SRC = Source("test", True)
ROOM = "B1-F1-R101"
KEY = SRC, ROOM
CFG = Settings(polarity=Polarity.FALLING, learn_count=5, stuck_count=50)


def send(m, seq, at=None, t=25, h=54, gas=320, f=1900, room=ROOM, source=SRC):
    raw = f"DATA,{room},{seq},{t:.1f},{h:.1f},{gas},{f}\n".encode()
    event, = decode(source, [raw])
    return m.observe(event, seq * 2 if at is None else at)


def learned(cfg=CFG):
    m = Monitor(cfg)
    for i in range(1, cfg.learn_count + 1):
        sample = send(m, i)
        assert sample.severity == Severity.UNKNOWN
    assert sample.baseline_ready
    return m


def test_causal_irregular_windows():
    m = Monitor(replace(CFG, window_s=6, min_samples=3))
    assert send(m, 1, 0, t=20).features[Sensor.TEMP].mean is None
    assert send(m, 2, 1.5, t=23).features[Sensor.TEMP].trend is None
    x = send(m, 3, 4, t=28).features[Sensor.TEMP]
    assert x.count == 3 and x.minimum == 20 and x.maximum == 28 and x.median == 23
    assert x.mean == pytest.approx(71 / 3)
    assert x.dispersion == pytest.approx((98 / 9) ** 0.5)
    assert x.trend == pytest.approx(2)
    assert x.rate == 2 and x.change == 8
    assert send(m, 4, 7, t=34).features[Sensor.TEMP].count == 3
    y = send(m, 5, 8, t=float("nan")).features[Sensor.TEMP]
    assert y.count == 0 and y.mean is None and y.age_s == 1
    assert send(m, 6, 10).features[Sensor.TEMP].rate is None


def test_duplicate_late_and_backwards_time_cannot_mutate():
    m = learned()
    state = m.rooms[KEY]
    assert send(m, 5, 11, t=65) is None
    assert send(m, 6, 9, t=65) is None
    assert send(m, 6, 10, t=65) is None
    assert send(m, 6, 12).severity == Severity.NORMAL
    assert send(m, 8, 16).health == Health.RECOVERING
    assert send(m, 7, 17, t=65) is None
    assert send(m, 0, 18, t=65) is None
    assert state.severity == Severity.UNKNOWN
    assert state.last == 16 and len(state.baseline.samples) == 6
    assert send(m, 9, 18).features[Sensor.TEMP].count == 2


def test_rollover_does_not_reset_features_or_baseline():
    m = Monitor(CFG)
    for i in range(6):
        s = send(m, (MOD - 5 + i) % MOD, at=i * 2)
    assert s.features[Sensor.TEMP].count == 6 and s.baseline_ready
    assert s.severity == Severity.NORMAL
    assert "ROLLOVER" in s.reasons


def test_provisional_restart_does_not_clear_alert():
    m = Monitor(CFG)
    for i in range(101, 107):
        send(m, i, at=2 * (i - 100))
    assert m.rooms[KEY].baseline.ready
    alert = send(m, 107, at=14, gas=2200)
    restart = send(m, 1, at=16, gas=-1)
    assert restart.incident_id == alert.incident_id
    assert restart.severity == Severity.CRITICAL
    assert not restart.baseline_ready and "POSSIBLE_RESTART" in restart.reasons
    assert restart.features[Sensor.TEMP].count == 1


def test_baseline_isolation_drift_and_freeze():
    m = learned(replace(CFG, baseline_count=8))
    b = m.rooms[KEY].baseline
    assert b.reference[Sensor.TEMP].center == 25
    for seq in range(6, 16):
        send(m, seq, t=25 + (seq - 5) / 10)
        send(m, seq, room="B1-F1-R102", t=32)
        send(m, seq, source=Source("other", True), t=22)
    assert 25 < b.reference[Sensor.TEMP].center < 26
    assert m.rooms[SRC, "B1-F1-R102"].baseline.reference[Sensor.TEMP].center == 32
    assert m.rooms[Source("other", True), ROOM].baseline.reference[Sensor.TEMP].center == 22
    before = list(b.samples)
    for i, kwargs in enumerate((dict(t=33), dict(gas=-1), dict(h=101),
                                dict(f=0), dict(gas=820), dict(gas=2200)), 16):
        assert not send(m, i, **kwargs).learned
    assert list(b.samples) == before
    assert not send(m, 22).learned  # active recovery must not train


def test_untrusted_startup_and_update_interval():
    m = Monitor(replace(CFG, update_s=4))
    assert not send(m, 1, gas=730).learned
    assert send(m, 2).learned
    assert not send(m, 3).learned
    assert send(m, 4).learned
    assert not m.rooms[KEY].baseline.ready
    assert not send(m, 5, gas=-1).learned


def test_unavailable_stale_and_suspect_indicators():
    m = Monitor(replace(CFG, stuck_count=3))
    send(m, 1)
    send(m, 2)
    s = send(m, 3)
    assert s.health == Health.DEGRADED and not s.learned
    assert s.features[Sensor.GAS].stuck
    for n in range(4, 7):
        s = send(m, n, gas=-1, f=0)
    assert s.features[Sensor.GAS].stale
    assert s.features[Sensor.OPTICAL].saturated
    assert s.features[Sensor.GAS].current.quality == Quality.UNAVAILABLE
    assert s.severity == Severity.UNKNOWN
    assert s.features[Sensor.OPTICAL].current.value == 0


@pytest.mark.parametrize("t,h,g,f", [
    (60, 98, -1, -1), (60, 101, 310, 1500),
    (float("nan"), float("nan"), 2100, -1), (float("inf"), 99, 4095, -1),
])
def test_immediate_critical_precedence(t, h, g, f):
    s = send(Monitor(CFG), 1, t=t, h=h, gas=g, f=f)
    assert s.severity == Severity.CRITICAL and s.health == Health.DEGRADED
    assert s.transition.action == "open" and "CRITICAL_OVERRIDE" in s.reasons
    assert any(e.role == "critical" for e in s.fusion.evidence)
    assert not s.baseline_ready and not s.learned


def test_invalid_missing_and_silence_never_mean_normal():
    m = learned()
    assert send(m, 6).severity == Severity.NORMAL
    for i, gas in enumerate((-1, 5000, -2, -1), 7):
        s = send(m, i, gas=gas)
        assert s.health == Health.DEGRADED and s.severity == Severity.UNKNOWN
    assert m.tick(*KEY, 26).health == Health.STALE
    assert m.tick(*KEY, 34).health == Health.OFFLINE
    assert m.tick(*KEY, 40) is None
    assert send(m, 11, 39) is None
    assert send(m, 11, 42).health == Health.RECOVERING


def test_persistence_hysteresis_escalation_and_recovery():
    m = Monitor(CFG)
    assert send(m, 1, gas=800).severity == Severity.UNKNOWN
    assert send(m, 2, gas=800).severity == Severity.UNKNOWN
    w = send(m, 3, gas=800)
    assert w.severity == Severity.WATCH and w.transition.action == "open"
    for i in range(4, 9):
        s = send(m, i, gas=700)
        assert s.transition is None and s.severity == Severity.WATCH
        assert s.fusion.holding
    for i in range(9, 12):
        s = send(m, i, gas=805, t=43)
    assert s.severity == Severity.WARNING and s.transition.action == "escalate"
    c = send(m, 12, gas=2100)
    assert c.transition.action == "escalate"
    assert send(m, 13, gas=2200).transition is None
    assert send(m, 14, gas=-1).incident_id == w.incident_id
    for i in range(15, 18):
        assert send(m, i).severity == Severity.CRITICAL
    clear = send(m, 18)
    assert clear.transition.action == "close"
    assert clear.transition.incident_id == w.incident_id and clear.incident_id is None
    assert clear.severity == Severity.UNKNOWN  # startup
    assert send(m, 19, t=62).incident_id != w.incident_id


def test_corroboration_cannot_count_multiple_rules_for_one_sensor():
    m = learned()
    for i in range(6, 9):
        s = send(m, i, gas=1100)
    assert len(s.fusion.evidence) >= 2
    assert s.fusion.contributors == (Sensor.GAS,)
    assert s.severity == Severity.WATCH


def test_context_conflict_and_deviation():
    m = learned()
    s = send(m, 6, gas=600, h=90, f=2400)
    assert {"CONFLICTING_EVIDENCE", "HIGH_HUMIDITY_CONTEXT"} <= set(s.reasons)
    assert any(e.rule == "GAS.DEVIATION" for e in s.fusion.evidence)
    assert s.fusion.contributors == (Sensor.GAS,)
    s = send(m, 7, t=60, gas=310, h=90, f=2400)
    assert "CONFLICTING_EVIDENCE" in s.reasons and s.severity == Severity.CRITICAL


def test_trend_and_candidate_freeze():
    m = Monitor(replace(CFG, min_samples=3))
    send(m, 1, t=25)
    send(m, 2, t=28)
    s = send(m, 3, t=31)
    assert [e.rule for e in s.fusion.evidence] == ["TEMP.TREND"]
    assert s.fusion.evidence[0].value == 1.5 and not s.learned


def test_polarity_is_explicit():
    assert not send(Monitor(), 1, f=1000).fusion.contributors
    assert send(Monitor(CFG), 1, f=1250).fusion.contributors == (Sensor.OPTICAL,)
    rising = replace(CFG, polarity=Polarity.RISING)
    assert not send(Monitor(rising), 1, f=1000).fusion.contributors
    assert send(Monitor(rising), 1, f=2550).fusion.contributors == (Sensor.OPTICAL,)


def test_gap_interrupts_candidates_and_active_recovery():
    m = Monitor(CFG)
    send(m, 1, t=45)
    send(m, 2, t=45)
    assert send(m, 4, t=45).incident_id is None
    c = send(m, 5, t=60)
    for i in (6, 7, 8, 10, 11, 12, 13):
        assert send(m, i).incident_id == c.incident_id
    assert send(m, 14).transition.action == "close"


def test_bounded_memory_and_explicit_capacity_failure():
    cfg = replace(CFG, capacity=2, window_count=5, baseline_count=7)
    m = Monitor(cfg)
    for i in range(500):
        send(m, i, gas=320 + i % 2, h=54 + i % 2, t=25 + i % 2, f=1900 + i % 2)
    state = m.rooms[KEY]
    assert len(state.baseline.samples) == cfg.baseline_count
    assert all(len(c.points) == cfg.window_count for c in state.window.channels.values())
    assert len(m.tracker.histories[KEY].seen) <= m.tracker.window + 1
    send(m, 1, room="B1-F2-R2", gas=2100)
    with pytest.raises(OverflowError):
        send(m, 1, room="B1-F3-R3")
    assert len(m.rooms) == 2 and m.rooms[SRC, "B1-F2-R2"].incident


@pytest.mark.parametrize("options", [
    {"persistence": 0}, {"min_samples": 1}, {"stale_s": 15}, {"capacity": 0},
    {"window_s": float("nan")}, {"noise_floor": (0, 0, 0, 0)}, {"polarity": "falling"},
])
def test_invalid_settings(options):
    with pytest.raises(ValueError):
        replace(CFG, **options)


def test_invalid_future_sequence_cannot_hide_later_critical_reading():
    m = learned()
    bad = send(m, 1000, at=12, h=150)
    assert "INVALID_RECORD" in bad.reasons
    assert m.tracker.histories[KEY].head == 5
    assert send(m, 6, at=14, gas=2200).severity == Severity.CRITICAL
    assert send(m, 7, at=16, gas=-2).severity == Severity.CRITICAL


def test_never_available_is_explicit():
    m = Monitor(CFG)
    assert m.tick(*KEY, 0) is None
    assert m.tick(*KEY, 14).health == Health.OFFLINE
    for seq in range(1, 5):
        s = send(m, seq, at=14 + 2 * seq, gas=-1)
    x = s.features[Sensor.GAS]
    assert x.age_s is None and x.stale and x.count == 0
    assert not s.baseline_ready and s.severity == Severity.UNKNOWN
