"""H5.3-C. Run the monitor dispatcher with disposable checkpoints and a memory UART."""
from dataclasses import replace
import hashlib
import sys

import pytest

from test_gateway_diagnostic import BOOT, IMAGE, MAC, MERGED, SYNC, bench, diag
from test_generation_recovery import app, responses, site
from test_section1 import reserved_partition

# Keep the real ESP1 verifier. The shared recovery fixture normally replaces it.
inspect_device = diag.recovery.inspect_device
snapshot = diag.recovery.snapshot


@pytest.fixture
def esp1(bench, site, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected recovery, gateway, receiver, write or second port path")

    rec = diag.recovery
    for name in ("authorize", "save_record", "manual_rom", "gateway_inputs", "inspect_gateway"):
        monkeypatch.setattr(rec, name, forbidden)
    for name in ("mounted_port", "inputs", "dashboard"):
        monkeypatch.setattr(app, name, forbidden)
    monkeypatch.setattr(rec, "station", lambda root: MAC.hex(":"))
    monkeypatch.setattr(rec, "release", lambda root: (IMAGE, MERGED))
    monkeypatch.setattr(rec, "inspect_device", inspect_device)
    bench.nvs = reserved_partition(137)
    bench.bad_digest = None

    def read_flash(rom, start, length):
        assert (start, length) == (0x9000, 0x5000)
        bench.events.append("NVS read")
        return bench.nvs

    def digest(rom, start, length):
        bench.events.append((start, length))
        data = {0x9000: bench.nvs, 0x10000: IMAGE}.get(start, MERGED[start:start+length])
        if start == bench.bad_digest:
            data = b"wrong"
        return hashlib.md5(data).hexdigest()

    monkeypatch.setattr(bench.rom, "read_flash", read_flash, raising=False)
    monkeypatch.setattr(bench.rom, "flash_md5sum", digest)
    monkeypatch.setattr(sys, "argv", ["monitor", "--build", "--inspect-rom", "bench"])
    responses(monkeypatch, "H5.3-C ISOLATED ESP1 COM99", "ONE MANUAL EN")
    return bench


@pytest.mark.parametrize("floor,request_number", [(6, 1), (137, 2), (2**64-2, 3)])
def test_observed_floor_after_close_and_recheck(esp1, floor, request_number, capsys):
    esp1.nvs = reserved_partition(floor)
    esp1.replies = [None]*(request_number-1) + [SYNC]

    def checked(*args):
        if esp1.events:
            assert esp1.events[-1] == "close"
        return snapshot(*args)

    esp1.snapshot.side_effect = checked
    app.main()
    assert esp1.snapshot.call_count == 2
    assert esp1.events == ["open"] + ["sync"]*request_number + [
        "mac", "attach", (0, 0x9000), (0xe000, 0x2000), "mac", (0x10000, len(IMAGE)),
        "NVS read", (0x9000, 0x5000), "mac", "close"]
    out = capsys.readouterr().out
    assert f"synchronized on request {request_number}" in out
    assert out.endswith("Protected host checkpoints unchanged.\n"
                        f"ROM inspection passed. Observed floor {floor}. No recovery authorized.\n")
    assert "private" not in out and MAC.hex(":") not in out


@pytest.mark.parametrize("fault,stage", [
    ("mac", "station identity"), ("encrypted", "security flags"),
    (0, "bootloader/partition"), (0xe000, "OTA selection"), (0x10000, "application digest"),
    (0x9000, "NVS digest"), ("short", "NVS read"), ("key", "protected NVS"),
    ("crc", "protected NVS"), ("inverse", "protected NVS"), ("zero", "protected NVS"),
    ("max", "protected NVS"), ("rollback", "host lower bound"), ("changed", "post-read identity"),
])
def test_device_and_floor_guards(esp1, fault, stage, monkeypatch, capsys):
    if type(fault) is int:
        esp1.bad_digest = fault
    elif fault == "mac":
        esp1.station = bytes(6)
    elif fault == "encrypted":
        esp1.encrypted = True
    elif fault == "changed":
        identities = iter([MAC, MAC, bytes(6)])
        monkeypatch.setattr(esp1.rom, "read_mac", lambda rom: next(identities))
    elif fault == "short":
        esp1.nvs = esp1.nvs[:-1]
    elif fault == "crc":
        esp1.nvs = esp1.nvs[:128]+bytes(32)+esp1.nvs[160:]
    elif fault == "key":
        esp1.nvs = reserved_partition(137, key=bytes(32))
    elif fault == "inverse":
        esp1.nvs = reserved_partition(137, inverse=1)
    else:
        esp1.nvs = reserved_partition({"zero": 0, "max": 2**64-1, "rollback": 5}[fault])
    with pytest.raises(diag.InspectionHold, match=stage):
        app.main()
    assert esp1.events[-1] == "close" and esp1.snapshot.call_count == 2
    assert "Observed floor" not in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["silent", "duplicate", "corrupt", "partial", "app", "flash", "swap"])
def test_transport_holds(esp1, failure, monkeypatch, capsys):
    requests = 0
    if failure == "silent":
        esp1.replies = [None]*3
        requests = 3
    elif failure == "duplicate":
        esp1.boot = [BOOT+BOOT]
    elif failure == "corrupt":
        esp1.replies = [b"private", SYNC]
        requests = 1
    elif failure == "partial":
        # Even a misleading timeout category must not cause a second write.
        def incomplete(rom):
            from test_gateway_diagnostic import FatalError
            rom.device.write(b"sync")
            esp1.boot = [b"\xc0"]
            rom.device.read(1)
            raise FatalError("No serial data received.")
        monkeypatch.setattr(esp1.rom, "sync", incomplete)
        requests = 1
    elif failure == "app":
        esp1.passive = [b"[DHT", b"22] private"]
    elif failure == "flash":
        esp1.boot = [b"SPI_FAST_FLASH_BOOT"]
    else:
        def inventory():
            if esp1.at > 8.4:
                esp1.adapter.location = "changed"
            return [esp1.adapter]
        monkeypatch.setattr(diag.list_ports, "comports", inventory)
    with pytest.raises(diag.InspectionHold) as exc:
        app.main()
    assert esp1.events == ["open"] + ["sync"]*requests + ["close"]
    assert esp1.snapshot.call_count == 2
    out = capsys.readouterr().out
    assert "Observed floor" not in out and "private" not in out+str(exc.value)
    if failure == "app":
        assert "NOW hold" not in out and "Application" in str(exc.value)


@pytest.mark.parametrize("failed", [False, True])
def test_checkpoint_mismatch_withholds_floor(esp1, failed, capsys):
    def changed(*args):
        state = snapshot(*args)
        if not esp1.events:
            return state
        return replace(state, local=replace(state.local, digest="changed"))
    esp1.snapshot.side_effect = changed
    if failed:
        esp1.replies = [b"bad"]
    with pytest.raises(diag.InspectionHold, match="checkpoint comparison"):
        app.main()
    assert esp1.events[-1] == "close" and esp1.snapshot.call_count == 2
    out = capsys.readouterr().out
    assert "Observed floor" not in out and "checkpoints unchanged" not in out


@pytest.mark.parametrize("answers", [
    ("H5.3-B ISOLATED ESP-M COM99",), ("H5.3-C ISOLATED ESP1 COM98",),
    ("H5.3-C ISOLATED ESP1 COM99", "no"),
])
def test_specific_approval_required(esp1, monkeypatch, answers):
    responses(monkeypatch, *answers)
    with pytest.raises(diag.InspectionHold):
        app.main()
    assert not esp1.handles


@pytest.mark.parametrize("flags", [
    ["--recover-rom", "mounted"], ["--handoff-wireless"], ["--port", "COM99"],
    ["--commission", "unused"], ["--relay", "unused"], ["--pilot"], ["--check-state"],
])
def test_exclusive_inspection(esp1, flags):
    sys.argv.extend(flags)
    with pytest.raises(SystemExit) as exc:
        app.main()
    assert exc.value.code == 2 and not esp1.handles
