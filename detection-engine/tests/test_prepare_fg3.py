"""Offline FG3 staging tests. All inputs are disposable synthetic fixtures."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from detection_engine.binding import Binding
from detection_engine.proof import Gate, load_keys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import prepare_fg3
finally:
    sys.path.pop(0)


def fixture_data(count=1):
    gateway = {"mac": "02:00:00:00:00:AA", "registry": {}}
    stations = []
    binding = {
        "site": "test_lab", "gateway": "demo", "environment": "synthetic",
        "demo_id": "00000000-0000-4000-8000-000000000001",
        "acquisition_id": "00000000-0000-4000-8000-000000000002",
        "nodes": {},
    }
    enrollment = {"acquisition_id": binding["acquisition_id"], "nodes": {}}
    for i in range(1, count + 1):
        room, alias = f"B1-F1-R{i}", f"test-{i}"
        mac = f"02:00:00:00:00:{i:02X}"
        stations.append(dict(room=room, alias=alias, mac=mac, gateway_mac=gateway["mac"]))
        gateway["registry"][room] = mac
        binding["nodes"][room] = alias
        enrollment["nodes"][alias] = (bytes([i]) * 32).hex()
    return dict(binding=binding, gateway=gateway, stations=stations), enrollment


def inputs(root, plan, enrollment):
    registration, private = root / "plan.json", root / "input.json"
    registration.write_text(json.dumps(plan), encoding="utf-8")
    private.write_text(json.dumps(enrollment), encoding="utf-8")
    return ["--plan", str(registration), "--enrollment", str(private),
            "--output", str(root / "bundle")]


def rejected(root, plan, enrollment):
    args = inputs(root, plan, enrollment)
    result = prepare_fg3.main([*args, "--write", "--authorize-operational"])
    assert result == 1
    assert not (root / "bundle").exists()


def test_default_is_dry_run(tmp_path, capsys):
    args = inputs(tmp_path, *fixture_data())
    before = set(tmp_path.iterdir())
    assert prepare_fg3.main(args[:-2]) == 0
    assert prepare_fg3.main(args) == 0
    assert "dry run" in capsys.readouterr().out
    assert set(tmp_path.iterdir()) == before


def test_cli(tmp_path):
    args = inputs(tmp_path, *fixture_data())
    command = [sys.executable, "-B", prepare_fg3.__file__, *args]
    for options, status in [([], 0), (["--write"], 0), (["--write"], 1)]:
        run = subprocess.run(command + options, cwd=tmp_path, capture_output=True)
        if run.returncode != status:
            pytest.fail("unexpected CLI status")
        if not options:
            assert not (tmp_path / "bundle").exists()
    assert (tmp_path / "bundle/READY").is_file()


@pytest.mark.parametrize("count", [1, 2, 3])
def test_round_trip_with_host_loaders(tmp_path, count):
    plan, enrollment = fixture_data(count)
    plan["stations"].reverse()
    args = inputs(tmp_path, plan, enrollment)
    assert prepare_fg3.main([*args, "--write"]) == 0
    root = tmp_path / "bundle"
    assert (root / "READY").is_file()
    binding = Binding.parse((root / "binding.json").read_text())
    assert binding.public() == plan["binding"]
    gate = Gate(load_keys(root / "enrollment.json", binding))
    for room, alias in binding.nodes:
        if gate.keys[room].hex() != enrollment["nodes"][alias]:
            pytest.fail("credential mapped to the wrong room")
    registry = (root / "firmware/MainUnit/LocalConfig.h").read_text()
    for slot, station in enumerate(plan["stations"], 1):
        room = station["room"]
        data = (root / f"firmware/Room{slot}/LocalConfig.h").read_text()
        assert '0x00, 0xAA}, "' + room + '"' in data
        assert '0x00, 0x' + station["mac"][-2:] + '}, "' + room + '"' in registry
    if os.name == "posix":
        assert root.stat().st_mode & 0o077 == 0
        assert (root / "enrollment.json").stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("address", [
    "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "01:00:00:00:00:01",
    "02:00:00:00:00", "02:00:00:00:00:GG", "02:00:00:00:00:01\n", None, 2,
])
@pytest.mark.parametrize("role", ["node", "gateway"])
def test_invalid_mac(tmp_path, address, role):
    plan, enrollment = fixture_data()
    gateway, node = plan["gateway"], plan["stations"][0]
    if role == "gateway":
        node["gateway_mac"] = gateway["mac"] = address
    else:
        node["mac"] = gateway["registry"][node["room"]] = address
    rejected(tmp_path, plan, enrollment)


@pytest.mark.parametrize("problem", [
    "duplicate station", "gateway reused", "duplicate alias", "gateway alias reused",
    "duplicate room", "wrong alias", "wrong peer", "wrong registry", "extra room",
    "missing room", "bad room", "long room", "bad site", "bad gateway", "bad node",
    "wrong mock source", "unexpected floor", "remote destination", "same IDs",
])
def test_registration_conflict(tmp_path, problem):
    plan, enrollment = fixture_data(2)
    binding, gateway = plan["binding"], plan["gateway"]
    first, second = plan["stations"]
    room = second["room"]
    if problem == "duplicate station":
        second["mac"] = gateway["registry"][room] = first["mac"]
    elif problem == "gateway reused":
        second["mac"] = gateway["registry"][room] = gateway["mac"].lower()
    elif problem == "duplicate alias":
        binding["nodes"][room] = first["alias"]
    elif problem == "gateway alias reused":
        second["alias"] = binding["nodes"][room] = binding["gateway"]
    elif problem == "duplicate room":
        second["room"] = first["room"]
    elif problem == "wrong alias":
        second["alias"] = first["alias"]
    elif problem == "wrong peer":
        second["gateway_mac"] = first["mac"]
    elif problem == "wrong registry":
        gateway["registry"][room] = first["mac"]
    elif problem == "extra room":
        gateway["registry"]["B1-F1-R3"] = first["mac"]
    elif problem == "missing room":
        plan["stations"].pop()
    elif problem in ("bad room", "long room"):
        invalid = 'B1-F1-R2"' if problem == "bad room" else "B1-F1-R123456789"
        second["room"] = invalid
        for mapping in (binding["nodes"], gateway["registry"]):
            mapping[invalid] = mapping.pop(room)
    elif problem == "bad site":
        binding["site"] = "x" * 49
    elif problem == "bad gateway":
        binding.update(environment="operational", gateway="bad/name")
    elif problem == "bad node":
        binding["nodes"][room] = second["alias"] = "bad node"
    elif problem == "wrong mock source":
        binding["gateway"] = "other"
    elif problem == "unexpected floor":
        second["floor"] = 0
    elif problem == "remote destination":
        binding.update(environment="operational", destination="example/us-east1")
    elif problem == "same IDs":
        binding["demo_id"] = binding["acquisition_id"]
    rejected(tmp_path, plan, enrollment)


@pytest.mark.parametrize("count", [0, 4])
def test_registry_capacity(tmp_path, count):
    rejected(tmp_path, *fixture_data(count))


@pytest.mark.parametrize("problem", [
    "short", "uppercase", "zero", "wrong type", "invalid hex", "duplicate",
    "missing", "extra", "wrong acquisition", "floor",
])
def test_enrollment_rejected(tmp_path, problem):
    plan, enrollment = fixture_data(2)
    nodes = enrollment["nodes"]
    if problem == "wrong acquisition":
        enrollment["acquisition_id"] = plan["binding"]["demo_id"]
    elif problem == "missing":
        nodes.pop("test-2")
    elif problem == "extra":
        nodes["extra"] = nodes["test-1"]
    elif problem == "floor":
        enrollment["floor"] = 0
    else:
        nodes["test-2"] = {
            "short": "a" * 62, "uppercase": "A" * 64, "zero": "0" * 64,
            "wrong type": 1, "invalid hex": "z" * 64, "duplicate": nodes["test-1"],
        }[problem]
    rejected(tmp_path, plan, enrollment)


@pytest.mark.parametrize("filename", ["plan.json", "input.json"])
def test_duplicate_json_fields(tmp_path, filename):
    args = inputs(tmp_path, *fixture_data())
    path = tmp_path / filename
    path.write_text(path.read_text().replace('"nodes":', '"nodes": {}, "nodes":', 1))
    assert prepare_fg3.main([*args, "--write"]) == 1
    assert not (tmp_path / "bundle").exists()


def test_explicit_operational_authorization(tmp_path):
    plan, enrollment = fixture_data()
    plan["binding"].update(environment="operational", gateway="test-gateway")
    args = inputs(tmp_path, plan, enrollment)
    assert prepare_fg3.main(args) == 0
    assert prepare_fg3.main([*args, "--write"]) == 1
    assert not (tmp_path / "bundle").exists()
    assert prepare_fg3.main([*args, "--authorize-operational", "--write"]) == 0
    binding = Binding.parse((tmp_path / "bundle/binding.json").read_text())
    assert binding.source.name == "gateway:test-gateway"


def test_no_overwrite(tmp_path):
    args = [*inputs(tmp_path, *fixture_data()), "--write"]
    root = tmp_path / "bundle"
    root.mkdir()
    assert prepare_fg3.main(args) == 1
    existing = root / "enrollment.json"
    existing.write_text("preserve")
    assert prepare_fg3.main(args) == 1
    assert list(root.iterdir()) == [existing]
    assert existing.read_text() == "preserve"


def test_git_tree_refused(tmp_path):
    tree = tmp_path / "worktree"
    tree.mkdir()
    (tree / ".git").touch()
    args = inputs(tmp_path, *fixture_data())
    args[-1] = str(tree / "bundle")
    assert prepare_fg3.main([*args, "--write"]) == 1
    assert not (tree / "bundle").exists()
    assert prepare_fg3.main(inputs(tree, *fixture_data())) == 1


def test_interruption_leaves_no_ready_bundle(tmp_path, monkeypatch):
    args = [*inputs(tmp_path, *fixture_data()), "--write"]
    original = os.open

    def fail_last(path, *args, **kwargs):
        if Path(path).name == "enrollment.json":
            raise OSError("simulated fault")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail_last)
    assert prepare_fg3.main(args) == 1
    assert (tmp_path / "bundle/binding.json").is_file()
    assert not (tmp_path / "bundle/READY").exists()


def test_no_disclosure(tmp_path, capsys):
    plan, enrollment = fixture_data()
    args = inputs(tmp_path, plan, enrollment)
    marker = enrollment["nodes"]["test-1"]
    assert prepare_fg3.main([*args, "--write"]) == 0
    for path in (tmp_path / "bundle").rglob("*"):
        if path.is_file() and path.name != "enrollment.json" and marker in path.read_text():
            pytest.fail("credential leaked to another artifact")
    enrollment["nodes"]["test-1"] += "!"
    args = inputs(tmp_path, plan, enrollment)
    assert prepare_fg3.main(args) == 1
    (tmp_path / "input.json").write_text(marker + "{")
    assert prepare_fg3.main(args) == 1
    with pytest.raises(SystemExit):
        prepare_fg3.main([*args, "--invalid-option"])
    output = capsys.readouterr()
    if marker in output.out + output.err or "Traceback" in output.err:
        pytest.fail("private diagnostic output")


def test_headers_with_firmware_validators(tmp_path):
    compiler = os.environ.get("FG3_CXX") or shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("set FG3_CXX to an installed C++ compiler for offline validation")
    args = inputs(tmp_path, *fixture_data(2))
    assert prepare_fg3.main([*args, "--write"]) == 0
    include = Path(__file__).resolve().parents[2] / "firmware/libraries/FireGuardCommon/src"
    source = tmp_path / "check.cpp"
    source.write_text("""
#include <FireGuardCommon.h>
#include "bundle/firmware/MainUnit/LocalConfig.h"
namespace first {
#include "bundle/firmware/Room1/LocalConfig.h"
}
namespace second {
#include "bundle/firmware/Room2/LocalConfig.h"
}
static_assert(validRegistry(registry, 2));
static_assert(validRegistry(&first::gatewayPeer, 1));
static_assert(validRegistry(&second::gatewayPeer, 1));
static_assert(sameField(registry[0].room, first::gatewayPeer.room));
static_assert(sameField(registry[1].room, second::gatewayPeer.room));
static_assert(sameField(first::gatewayPeer.address, second::gatewayPeer.address));
static_assert(first::gatewayPeer.address[5] == 0xAA);
static_assert(registry[0].address[5] == 1 && registry[1].address[5] == 2);
""", encoding="ascii")
    subprocess.run([compiler, "-std=c++17", "-fsyntax-only", "-I", str(include), str(source)],
                   cwd=tmp_path, check=True)
