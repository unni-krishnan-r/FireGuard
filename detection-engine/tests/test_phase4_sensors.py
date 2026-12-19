"""FG3 sensor decision boundaries. Synthetic frames and disposable v5 checkpoints."""
from dataclasses import replace
from math import inf, nan

import pytest

from detection_engine.advisory import eligible
from detection_engine.contract import Kind, Quality
from detection_engine.proof import decode_frame
from detection_engine.settings import Polarity, Sensor
from test_restart import KEYS, R, ROOMS, SRC, RestartRuntime, config, item, send, tick, wire


@pytest.mark.parametrize("temperature,humidity,tq,hq", [
    (-40.01, 53, Quality.INVALID, Quality.VALID),
    (80.01, 53, Quality.INVALID, Quality.VALID),
    (25, 100.01, Quality.VALID, Quality.INVALID),
    (25, -0.01, Quality.VALID, Quality.INVALID),
    (-40, 100, Quality.VALID, Quality.VALID),
    (80, 0, Quality.VALID, Quality.VALID),
    (-inf, inf, Quality.INVALID, Quality.INVALID),
    (nan, nan, Quality.UNAVAILABLE, Quality.UNAVAILABLE),
])
def test_validate_before_precision_conversion(temperature, humidity, tq, hq):
    raw = wire(2, 3, t=temperature, h=humidity)
    data = decode_frame("DATA3,"+raw.hex(), SRC, KEYS)
    assert data.authentic and data.raw == raw
    temp, hum = data.event.reading.measurements[:2]
    assert (temp.quality, hum.quality) == (tq, hq)
    assert (data.event.kind == Kind.INVALID) == (Quality.INVALID in (tq, hq))
    assert (temp.value is None) == (tq != Quality.VALID)
    assert (hum.value is None) == (hq != Quality.VALID)


def test_invalid_humidity_preserves_ordered_sibling_persistence(tmp_path):
    cfg = config(tmp_path/"state")
    with RestartRuntime(cfg, KEYS) as rt:
        def faulty(q):
            return wire(1, q, t=47, h=100.01, g=960)
        for q in (1, 2, 4, 5, 6):
            s = send(rt, faulty(q), 2*q)
            assert s.health == "DEGRADED" and not s.learned
            assert {"INVALID_RECORD", "HUM_INVALID"} <= set(s.reasons)
            assert not eligible(s)
            assert tuple(s.fusion.contributors) == (Sensor.TEMP, Sensor.GAS)
            assert s.severity == ("WARNING" if q == 6 else "UNKNOWN")
            # Neither an exact duplicate nor a late gap fill may supply another vote.
            assert rt.process(item(faulty(q),2*q+.2)) is None
            if q == 4:
                assert rt.process(item(faulty(3),2*q+.3)) is None
            assert not rt.requests()
        assert rt.health()["active"] == 1
        assert rt.store.unresolved(R) == 0
        for q in range(7, 15):
            held = send(rt, wire(1,q,h=inf), 2*q)
            assert held.incident_id == s.incident_id and held.severity == "WARNING"
        hot = send(rt, wire(2,1,t=nan,h=inf,g=2200,o=-1), 32)
        assert hot.incident_id == s.incident_id and hot.severity == "CRITICAL"
        assert "CRITICAL_OVERRIDE" in hot.reasons and not eligible(hot)


@pytest.mark.parametrize("direction,opposite,expected", [
    (Polarity.FALLING, 2800, 1100),
    (Polarity.RISING, 1100, 2800)
])
def test_direction_conflict_does_not_flip_configuration(tmp_path, direction, opposite, expected):
    cfg = config(tmp_path/"state")
    cfg = replace(cfg, settings=replace(cfg.settings, polarity=direction))
    with RestartRuntime(cfg, KEYS) as rt:
        alone = send(rt, wire(1,1,o=opposite), 2)
        assert "OPTICAL_DIRECTION_CONFLICT" not in alone.reasons
        assert Sensor.OPTICAL not in alone.fusion.contributors
        pos = send(rt, wire(1,2,o=expected), 4)
        assert Sensor.OPTICAL in pos.fusion.contributors
        hot = send(rt, wire(2,1,o=opposite,t=66), 6)
        assert "OPTICAL_DIRECTION_CONFLICT" in hot.reasons
        room_status = rt.health()["freshness"][R]
        assert "OPTICAL_DIRECTION_CONFLICT" in room_status["sensor_faults"]
        assert room_status["polarity"] == direction
        assert hot.severity == "CRITICAL" and hot.health == "DEGRADED"
        assert Sensor.OPTICAL not in hot.fusion.contributors
        assert not hot.learned
        other = send(rt, wire(1,1,room=ROOMS[1],o=1850), 8)
        assert "OPTICAL_DIRECTION_CONFLICT" not in other.reasons
        assert rt.cfg.settings.polarity == direction


def test_unknown_cannot_be_overridden_on_reopen(tmp_path):
    cfg = config(tmp_path/"state")
    unknown = replace(cfg,settings=replace(cfg.settings,polarity=Polarity.UNKNOWN))
    with RestartRuntime(unknown, KEYS) as rt:
        for q in range(1, 4):
            s = send(rt, wire(1,q,g=901,t=46,o=1100), 2*q)
            assert "OPTICAL_POLARITY_UNKNOWN" in s.reasons
            assert s.health == "DEGRADED" and Sensor.OPTICAL not in s.fusion.contributors
        assert s.severity == "WARNING"
        incident = s.incident_id
        assert "OPTICAL_POLARITY_UNKNOWN" in rt.health()["freshness"][R]["sensor_faults"]
    with pytest.raises(ValueError):
        RestartRuntime(cfg, KEYS)
    with RestartRuntime(unknown, KEYS) as rt:
        for q in range(1, 101):
            s = send(rt, wire(2,q,t=26+q%3*.1,h=52+q%4,g=310+q%6,o=1840+q%7), 8+2*q)
            assert s.incident_id == incident and s.health == "DEGRADED" and not s.learned
        assert tick(rt, 230)[0].incident_id == incident


def test_known_stuck_and_missing_hold_and_recover(tmp_path):
    cfg = config(tmp_path/"state")
    with RestartRuntime(cfg, KEYS) as rt:
        for q in range(1, 22):
            snap = send(rt, wire(1,q,t=66 if q<=11 else 26, o=1850), 2*q)
            assert snap.severity == "CRITICAL"
            if q >= cfg.settings.stuck_count:
                assert "OPTICAL_STUCK" in snap.reasons and snap.health == "DEGRADED"
        incident = snap.incident_id
        for q in range(22, 31):
            snap = send(rt, wire(1,q,t=nan,h=nan,g=-1,o=-1), 2*q)
            assert snap.incident_id == incident
            assert all(x.current.value is None for x in snap.features.values())
        assert all(x.stale for x in snap.features.values())
        for q in range(31, 63):
            s = send(rt, wire(1,q,t=26+q%3*.1,h=52+q%4,g=310+q%6,o=1840+q%7), 2*q)
            if s.incident_id is None:
                assert s.transition.action == "close" and s.transition.incident_id == incident
                assert q >= 30 + cfg.settings.recovery
                break
        else:
            pytest.fail("known polarity and fresh qualified readings failed to recover")
