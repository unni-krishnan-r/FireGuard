"""Deterministic signed RoomNode observations, disposable SQLite, no worker or device."""
from pathlib import Path
import re

import pytest

from detection_engine.fg3_emulator import FG3EmulatorRuntime
from test_fg3_emulator import pending
from test_restart import KEYS, R, config, send, tick, wire


def samples(rt):
    return [m["payload"] for m in pending(rt) if m["kind"] == "telemetry"]


def test_room1_configures_future_adc_channels():
    # Core 3.3.0 ignores per-pin attenuation until analogRead attaches a channel.
    sketch = Path(__file__).resolve().parents[2] / "firmware/Room1/Room1.ino"
    source = re.sub(r"//.*", "", sketch.read_text(encoding="utf-8"))
    setup = source.split("void setup()", 1)[1].split("void loop()", 1)[0]
    calls = re.findall(r"\b(analog\w+)\s*\(\s*([^)]*?)\s*\)", setup)
    assert calls == [("analogReadResolution", "12"), ("analogSetAttenuation", "ADC_11db")]
    assert re.search(r"#define\s+MQ2_AO_PIN\s+34\b", source)
    assert re.search(r"r\.gas\s*=\s*readAnalogAverage\(MQ2_AO_PIN\)", source)


@pytest.mark.parametrize("gas,quality,fault,severity", [
    (-1, "unavailable", "GAS_UNAVAILABLE", "UNKNOWN"),
    (-2, "invalid", "GAS_INVALID", "UNKNOWN"),
    (0, "valid", "GAS_SATURATED", "UNKNOWN"),
    (317, "valid", None, "UNKNOWN"),
    (4095, "valid", "GAS_SATURATED", "CRITICAL"),
    (4096, "invalid", "GAS_INVALID", "UNKNOWN"),
])
def test_mq2_signed_field_to_reopened_receipt(tmp_path, gas, quality, fault, severity):
    cfg = config(tmp_path/"adc.sqlite")
    raw = wire(1, 1, g=gas, o=1867, ms=599999 if gas == -1 else 600001)
    assert int.from_bytes(raw[32:36], "little", signed=True) == gas
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        decision = send(rt, raw, 2)
        assert decision.severity == severity
        if fault:
            assert decision.health == "DEGRADED" and not decision.learned
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        telemetry, = samples(rt)
        assert telemetry["fields"]["mq2_adc"] == {
            "quality": quality, "value": gas if quality == "valid" else None}
        assert telemetry["fields"]["flame_adc"] == {"quality": "valid", "value": 1867}
        assert telemetry["fg3"]["faults"] == ([fault] if fault else [])
        assert telemetry["fg3"]["severity"] == severity


def test_normal_ramp_and_nuisance(tmp_path):
    with FG3EmulatorRuntime(config(tmp_path/"ramp.sqlite"), KEYS) as rt:
        def observe(q, **changes):
            values = dict(t=26+q%3/10, h=53+q%4, g=310+q%5, o=1850+q%7)
            return send(rt, wire(1, q, **(values | changes)), q*2.1)

        for q in range(1, 21):
            normal = observe(q)
            assert normal.incident_id is None
        assert normal.severity == "NORMAL" and normal.health == "HEALTHY"
        # Humidity is context only. An isolated noncritical gas excursion must not open.
        for q in range(21, 27):
            nuisance = observe(q, h=92, g=970 if q == 23 else 310+q)
            assert "HIGH_HUMIDITY_CONTEXT" in nuisance.reasons
            assert nuisance.incident_id is None
        ramp = [observe(q, t=q) for q in range(27, 47)]
        assert any(e.rule == "TEMP.TREND" for s in ramp for e in s.fusion.evidence)
        assert next(q for q, s in enumerate(ramp, 27) if s.severity == "WATCH") < 43
        assert ramp[-1].severity == "WATCH" and rt.counts["open"] == 1


def test_zero_and_silence_cannot_clear_gas_peak(tmp_path):
    cfg = config(tmp_path/"silence.sqlite")
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        peak = send(rt, wire(1, 1, g=2100), 2)
        assert peak.severity == "CRITICAL"
        for q in range(2, 9):
            held = send(rt, wire(1, q, g=0, o=1850+q), 2*q)
            assert held.incident_id == peak.incident_id and held.health == "DEGRADED"
            assert "GAS_SATURATED" in held.reasons
        last = rt.monitor.rooms[rt.cfg.binding.source, R].last
        assert tick(rt, last+5.99) is None
        for age, health in [(6, "STALE"), (14, "OFFLINE")]:
            silent, _ = tick(rt, last+age)
            assert silent.health == health and silent.incident_id == peak.incident_id
            assert pending(rt)[-1]["payload"]["fg3"]["verified_ms"] is None
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        state = rt.monitor.rooms[rt.cfg.binding.source, R]
        assert state.health == "OFFLINE" and state.severity == "CRITICAL"
        assert state.incident == peak.incident_id
        restored = send(rt, wire(1, 9, g=317), 32)
        assert restored.health == "RECOVERING" and restored.incident_id == peak.incident_id


def test_falling_optical_combined_heat_and_restart(tmp_path):
    cfg = config(tmp_path/"recovery.sqlite")
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        for q in range(1, 7):
            snap = send(rt, wire(1, q, o=1100+q, g=900+q if q > 3 else 310+q), q*2)
            assert snap.severity == ("UNKNOWN" if q < 3 else "WATCH" if q < 6 else "WARNING")
        incident = snap.incident_id
        peak = send(rt, wire(1, 7, t=60), 14)
        assert peak.severity == "CRITICAL" and peak.incident_id == incident
        for q in range(8, 12):
            assert send(rt, wire(1, q, g=310+q, h=53+q%3), q*2).incident_id == incident
        assert samples(rt)[-1]["fg3"]["recovery"] == "provisional"
    with FG3EmulatorRuntime(cfg, KEYS) as rt:
        for q in range(12, 16):
            held = send(rt, wire(1, q, g=310+q), q*2)
            assert held.severity == "CRITICAL" and held.incident_id == incident
            decision = samples(rt)[-1]["fg3"]
            assert decision["recovery"] == ("requalifying" if q < 15 else "provisional")
            assert decision["health"] == "RECOVERING"
        closed = send(rt, wire(1, 16, g=326), 32)
        assert closed.transition.action == "close" and closed.transition.incident_id == incident
        assert rt.health()["freshness"][R]["guarded_incident"] == incident
