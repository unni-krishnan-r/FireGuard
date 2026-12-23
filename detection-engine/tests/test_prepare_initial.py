"""C3-B offline pin, host, and constant-evaluated device checks."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from test_prepare_fg3 import fixture_data, inputs, prepare_fg3

ROOT = Path(__file__).resolve().parents[2]
FW = ROOT / "firmware"
LIB = FW / "libraries/FireGuardCommon/src"
sys.path.insert(0, str(ROOT / "detection-engine/tools"))
try:
    import prepare_initial
finally:
    sys.path.pop(0)


def stage(root, operational=False):
    plan, auth = fixture_data()
    if operational:
        plan["binding"].update(environment="operational", gateway="test-gateway")
    args = inputs(root, plan, auth)
    assert prepare_fg3.main([*args, "--write", "--authorize-operational"]) == 0
    return [*args[:4], "--bundle", args[5], "--trusted-minimum", "41", "--approved-floor", "42"]


def output(root):
    return ["--output", str(root / "private"), "--authorize-initial"]


def test_approved_header(tmp_path, capsys):
    args = stage(tmp_path)
    assert prepare_initial.main(args) == 0
    assert not (tmp_path / "private").exists()
    assert prepare_initial.main(args + output(tmp_path)[:-1]) == 1
    assert prepare_initial.main(args + output(tmp_path)) == 0
    pin = tmp_path / "private/EnrollmentPin.h"
    header = pin.read_text()
    assert "42ULL, ~42ULL" in header
    assert prepare_initial.main(args + output(tmp_path)) == 1
    assert pin.read_text() == header
    captured = capsys.readouterr()
    octets = bytes.fromhex("".join(re.findall(r"0x([0-9A-F]{2})", header)))
    key = bytes([1]) * 32
    if octets[12:] != hashlib.sha256(key).digest():
        pytest.fail("incorrect credential fingerprint")
    if key in octets or key.hex() in header + captured.out + captured.err:
        pytest.fail("credential disclosed")
    assert octets[:12] == bytes.fromhex("0200000000010200000000aa")


def test_operational_consent(tmp_path):
    args = stage(tmp_path, operational=True) + output(tmp_path)
    assert prepare_initial.main(args) == 1
    assert not (tmp_path / "private").exists()
    assert prepare_initial.main([*args, "--authorize-operational"]) == 0


@pytest.mark.parametrize("case", ["success", "missing consent", "unapproved", "bad pin",
                                  "unexpected target", "partial", "lost ack", "exception"])
def test_fixture_transfer(tmp_path, case, capsys):
    args = stage(tmp_path, operational=True) + output(tmp_path)
    assert prepare_initial.main([*args, "--authorize-operational"]) == 0
    if case == "bad pin":
        (tmp_path / "private/EnrollmentPin.h").write_text("wrong pin")

    class Fixture:
        writes = 0
        packet = None

        def readline(self):
            if case == "unexpected target":
                return b"FG3 HOLD\r\n"
            if not self.writes:
                return b"FG3 WAIT\r\n"
            return b"" if case == "lost ack" else b"FG3 STORED\r\n"

        def write(self, packet):
            self.writes += 1
            self.packet = packet
            if case == "exception":
                raise OSError(packet.hex())
            if packet != b"FG3I" + bytes([1]) * 32:
                pytest.fail("incorrect binary transfer")
            return 12 if case == "partial" else len(packet)

    fixture = Fixture()
    result = prepare_initial.transfer_once(
        fixture, plan=tmp_path / "plan.json", bundle=tmp_path / "bundle",
        enrollment=tmp_path / "input.json", trusted_minimum="41", approved_floor="42",
        pin_dir=tmp_path / "private", authorize_initial=case != "missing consent",
        authorize_operational=case != "unapproved")
    assert result == (case == "success")
    assert fixture.writes == int(case in ("success", "partial", "lost ack", "exception"))
    if fixture.packet is not None and any(fixture.packet):
        pytest.fail("transfer buffer retained private bytes")
    output_text = capsys.readouterr()
    if (bytes([1]) * 32).hex() in output_text.out + output_text.err:
        pytest.fail("transport diagnostic disclosed credential")


@pytest.mark.parametrize("bad", ["40", "-1", "0", "42.0", "042", str(2**64-1), str(2**64)])
def test_forbidden_floor(tmp_path, bad):
    args = stage(tmp_path)
    args[-1] = bad
    assert prepare_initial.main(args + output(tmp_path)) == 1
    assert not (tmp_path / "private").exists()


@pytest.mark.parametrize("damage", [
    "incomplete", "wrong station", "wrong peer", "swapped key", "wrong acquisition",
    "malformed", "same source", "bad binding", "zero", "truncated",
])
def test_inconsistent_inputs(tmp_path, capsys, damage):
    args = stage(tmp_path)
    root = tmp_path / "bundle"
    path = root / "enrollment.json"
    auth = json.loads(path.read_text())
    marker = auth["nodes"]["test-1"]
    if damage == "incomplete":
        (root / "READY").unlink()
    elif damage in ("wrong station", "wrong peer"):
        slot = "MainUnit" if damage == "wrong station" else "Room1"
        (root / "firmware" / slot / "LocalConfig.h").write_text("mismatched")
    elif damage == "same source":
        args[3] = str(path)
    elif damage == "bad binding":
        (root / "binding.json").write_text("{}")
    elif damage == "malformed":
        path.write_text(marker + "{")
    else:
        if damage == "wrong acquisition":
            auth["acquisition_id"] = "00000000-0000-4000-8000-000000000009"
        else:
            auth["nodes"]["test-1"] = {
                "swapped key": (bytes([2]) * 32).hex(), "zero": "0" * 64,
                "truncated": marker[:-2],
            }[damage]
        path.write_text(json.dumps(auth))
    assert prepare_initial.main(args + output(tmp_path)) == 1
    assert not (tmp_path / "private").exists()
    capture = capsys.readouterr()
    if marker in capture.err + capture.out or "Traceback" in capture.err:
        pytest.fail("private input leaked")


def test_no_erase_or_runtime_enrollment():
    sources = [LIB / name for name in ("Enrollment.h", "RoomProof.h", "NvsGuard.cpp", "NvsStore.h")]
    sources.extend(FW.glob("*/*.ino"))
    for source in sources:
        assert not re.search(r"\b(?:nvs_\w*erase\w*|esp_partition_erase_range)\s*\(", source.read_text())
    assert "fg3::enroll(" not in (FW / "Room1/Room1.ino").read_text()
    assert "reserveGeneration(" in (LIB / "RoomProof.h").read_text()


def test_device_faults_and_pin(tmp_path):
    compiler = os.environ.get("FG3_CXX") or shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("set FG3_CXX for C++17 constant-evaluated checks")
    args = stage(tmp_path)
    assert prepare_initial.main(args + output(tmp_path)) == 0
    src = tmp_path / "pin.cpp"
    src.write_text("""
#include <Enrollment.h>
#include "private/EnrollmentPin.h"
#include "bundle/firmware/Room1/LocalConfig.h"
#include "bundle/firmware/MainUnit/LocalConfig.h"
static_assert(fg3::matches(enrollmentPin, gatewayPeer, registry[0].address));
static_assert(enrollmentPin.initial.value == 42);
static_assert(enrollmentPin.initial.inverse == ~42ULL);
""", encoding="ascii")
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-fsyntax-only",
                    "-I", str(LIB), str(src), str(FW / "tests/enrollment_checks.cpp"),
                    str(FW / "tests/host_checks.cpp")], cwd=tmp_path, check=True)
