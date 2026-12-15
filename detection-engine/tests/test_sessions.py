"""Only injected devices, deterministic mock streams and temporary stores."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from detection_engine import gateway, recording
from detection_engine.delivery import MockBackend, MOCK_NOTICE, REPLAY_NOTICE
from detection_engine.lab import arguments, run
from detection_engine.runtime import Config, Runtime
from detection_engine.settings import Settings, Polarity


def cli(tmp_path, command="record-demo", *extra):
    if command in ("session-check", "session-replay"):
        return arguments([command, "--session", str(tmp_path/"session"), *extra])
    live = ["--port", "MOCK", "--room", "B1-F1-R101", "--room", "B1-F1-R102",
            "--retry-delay", ".05"] if command == "live" else []
    return arguments([command, "--db", str(tmp_path/"test.sqlite"), "--record",
                      str(tmp_path/"session"), "--monitor-seconds", "0", *live, *extra])


def read(tmp_path, name):
    return json.loads((tmp_path/"session"/name).read_text())


def test_full_mock_record_replay_and_quality(tmp_path, monkeypatch):
    receiver = MockBackend(failures=1)
    monkeypatch.setattr(gateway, "MockBackend", lambda **kw: receiver)
    info = run(cli(tmp_path, "record-demo", "--telemetry-every", "1"))
    assert info["notice"] == MOCK_NOTICE and info["recording"] == "sealed"
    assert info["pending"] == info["dead"] == 0 and info["delivery"]["retries"] == 1
    counts = info["counters"]
    assert counts["health_OFFLINE"] == 2 and counts["ignored_temporal"] == 1
    assert counts["open"] == counts["close"] == 1
    assert counts["disconnect"] == counts["diagnostic"] == counts["malformed"] == 2
    schema = json.loads((Path(__file__).parents[1]/"docs/proposal-v1.schema.json").read_text())
    incident_ids = set()
    for key, envelope in receiver.received.items():
        assert set(envelope) == set(schema["required"])
        assert envelope["notice"] in schema["properties"]["notice"]["enum"]
        assert envelope["synthetic"] and envelope["idempotency_key"] == key
        if envelope["kind"] == "incident":
            incident_ids.add(envelope["payload"]["incident_id"])
        if envelope["kind"] == "health" and envelope["payload"]["health"] == "OFFLINE":
            if envelope["room"] == "B1-F1-R101":
                assert envelope["payload"]["severity"] == "CRITICAL"
    assert len(incident_ids) == 1
    meta = read(tmp_path, "session.json")
    assert meta["synthetic"] and meta["source_type"] == "mock_serial"
    for k in ("device_id", "boot_id", "gateway_id", "uptime_ms", "acquired_utc"):
        assert meta[k] is None
    assert meta["context"]["calibration"] is None
    path = tmp_path/"session/observations.jsonl"
    rows = list(recording.records(path))
    assert "gateway ready" not in path.read_text() and "DATA,partial" not in path.read_text()
    valid = [r for r in rows if r["raw"]]
    assert valid[0]["raw"] == "DATA,B1-F1-R101,1,25.0,50.0,310,1800"
    assert valid[1]["fields"]["flame_adc"] == dict(value=0, quality="valid")
    assert valid[1]["fields"]["mq2_adc"] == dict(value=None, quality="unavailable")
    assert any(r["fields"]["mq2_adc"]["quality"] == "invalid" for r in valid)
    checked = run(cli(tmp_path, "session-check"))
    assert checked["verified"] and checked["rooms"]["B1-F1-R101"]["duplicate"] == 1
    assert checked["rooms"]["B1-F1-R101"]["provisional_skipped"] == 2
    assert checked["rooms"]["B1-F1-R102"]["mq2_adc_invalid"] == 1
    sleeps = []
    monkeypatch.setattr(gateway, "sleep", sleeps.append)
    replay_db = tmp_path/"replay.sqlite"
    replay = run(cli(tmp_path, "session-replay", "--speed", "2", "--db", str(replay_db)))
    assert replay["equivalent"] and replay["identical_decisions"] == len(rows)
    assert sum(sleeps) == pytest.approx((rows[-1]["at_s"]-rows[0]["at_s"])/2)
    assert replay["notice"] == REPLAY_NOTICE and replay["original_source"] == "mock_serial"
    with closing(sqlite3.connect(replay_db)) as db:
        assert all(json.loads(r[0])["notice"] == REPLAY_NOTICE for r in db.execute("SELECT body FROM pending"))
    assert replay["pending"] > 0
    with pytest.raises(ValueError):
        run(cli(tmp_path, "session-replay", "--db", str(replay_db)))


def test_real_entrypoint_mock_only(tmp_path):
    a = [sys.executable, "-m", "detection_engine"]
    result = subprocess.run(a+["record-demo", "--record", str(tmp_path/"session"),
                               "--db", str(tmp_path/"mock.db")], capture_output=True, check=True)
    assert json.loads(result.stdout)["recording"] == "sealed"
    assert b'"event":"monitor"' in result.stderr
    result = subprocess.run(a+["session-replay", "--session", str(tmp_path/"session")],
                            capture_output=True, check=True)
    assert json.loads(result.stdout)["equivalent"]


def test_discovery_never_opens_port_or_logs_identity(tmp_path, monkeypatch):
    opener = Mock(side_effect=AssertionError("unexpected device open"))
    monkeypatch.setattr(gateway.serial, "Serial", opener)
    device = SimpleNamespace(device="COM77", vid=123, pid=321, serial_number="private")
    monkeypatch.setattr(gateway.list_ports, "comports", lambda: [device])
    report = run(arguments(["ports"]))
    assert report["ports"] == [dict(device="COM77", vid=123, pid=321)]
    with pytest.raises(SystemExit, match="unavailable"):
        run(cli(tmp_path, "live"))
    assert not opener.called and not (tmp_path/"session").exists()


def test_live_command_with_injected_device_never_physical(tmp_path):
    a = cli(tmp_path, "live", "--duration", "25", "--optical", "falling")
    mock = gateway.MockSerial()
    report = gateway.capture(a, mock=mock)
    assert report["active"] == 1 and not mock.is_open
    assert read(tmp_path, "session.json")["source_type"] == "mock_serial"
    assert report["notice"] == MOCK_NOTICE and report["counters"]["health_OFFLINE"] >= 1
    assert run(cli(tmp_path, "session-replay"))["equivalent"]


@pytest.mark.parametrize("failure", [PermissionError, OSError])
def test_port_errors_incomplete(tmp_path, failure, caplog):
    device = Mock(side_effect=failure("private"))
    device.clock.side_effect = iter(range(100))
    with pytest.raises(SystemExit, match="permissions"):
        gateway.capture(cli(tmp_path, "live", "--retries", "0"), mock=device)
    assert not read(tmp_path, "incomplete.json")["complete"] and "private" not in caplog.text
    with pytest.raises(ValueError, match="unsealed"):
        run(cli(tmp_path, "session-check"))


@pytest.mark.parametrize("failure", [KeyboardInterrupt, RuntimeError])
def test_source_interruption_does_not_seal(tmp_path, failure):
    class Broken(gateway.MockSerial):
        def read(self, size):
            if self.at > 4:
                raise failure
            return super().read(size)
    mock = Broken()
    with pytest.raises(failure):
        gateway.capture(cli(tmp_path), mock=mock)
    assert not mock.is_open and not (tmp_path/"session/manifest.json").exists()
    with Runtime(Config(database=tmp_path/"test.sqlite", settings=Settings(polarity=Polarity.FALLING))) as rt:
        assert rt.health()["active"] == 1


@pytest.mark.parametrize("phase", ["receive", "processed", "fsync"])
def test_recording_failure_stops_and_preserves_checkpoint(tmp_path, monkeypatch, phase):
    if phase == "fsync":
        monkeypatch.setattr(recording.os, phase, Mock(side_effect=OSError("fault")))
    else:
        original = getattr(recording.Recorder, phase)

        def broken(self, *args):
            if self.index > 15:
                raise OSError("fault")
            return original(self, *args)
        monkeypatch.setattr(recording.Recorder, phase, broken)
    mock = gateway.MockSerial()
    with pytest.raises(OSError):
        gateway.capture(cli(tmp_path), mock=mock)
    assert not mock.is_open and not read(tmp_path, "incomplete.json")["complete"]
    with pytest.raises(ValueError, match="unsealed"):
        run(cli(tmp_path, "session-replay"))
    with Runtime(Config(database=tmp_path/"test.sqlite", settings=Settings(polarity=Polarity.FALLING))) as rt:
        assert rt.health()["rooms"] == 2


@pytest.mark.parametrize("name", recording.FILES)
def test_modified_session_rejected(tmp_path, name):
    run(cli(tmp_path))
    target = tmp_path/"session"/name
    target.write_bytes(target.read_bytes()+b" ")
    with pytest.raises(ValueError, match="integrity"):
        run(cli(tmp_path, "session-replay"))
    with pytest.raises(ValueError):
        run(cli(tmp_path))


def test_notes_and_model_fallback(tmp_path):
    notes = tmp_path/"notes.json"
    notes.write_text('{"calibration":"unknown","room_notes":"mock"}')
    report = run(cli(tmp_path, "record-demo", "--mode", "hybrid", "--metadata", str(notes)))
    assert report["effective"] == "rule" and report["counters"]["open"] == 1
    assert read(tmp_path, "session.json")["context"]["room_notes"] == "mock"
    assert read(tmp_path, "session.json")["software"]["model_sha256"] is None
    notes.write_text('{"password":"forbidden"}')
    with pytest.raises(ValueError):
        recording.metadata(notes)
