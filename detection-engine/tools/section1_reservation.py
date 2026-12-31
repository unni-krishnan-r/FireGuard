"""Release 01 only. Reconcile an already booted ESP1 before first acquisition.

Manual ROM entry is required. No automatic reset, stub, flash write or serial log.
"""
import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import ctypes as c
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import struct
import sys
import zlib

import serial
from serial.tools import list_ports

from detection_engine.delivery import encode
from section1_capture import _Blob, _Protected, first_generation, registration


def require(condition):
    if not condition:
        raise ValueError("reservation check failed")


class InspectionHold(ValueError):
    """Only static operation labels and fixed failure categories reach the CLI."""


def sync_rom(rom, device):
    """One sync only. On a timeout, listen for a Room1 heartbeat without logging serial bytes."""
    try:
        rom.sync()
    except Exception as exc:
        if type(exc).__name__ != "FatalError":
            raise
        message = str(exc)
        if message == "No serial data received." or message.startswith("Invalid head of packet"):
            # The serial port has a 300 ms read timeout. Cover one 2 s sampling cycle.
            sample = b"".join(device.read(256) for _ in range(9))
            if b"[TX] radio unavailable" in sample or b"[DHT22] One or more channels unavailable" in sample:
                reason = "RoomNode application output detected"
            elif not sample and message == "No serial data received.":
                reason = "no serial reply"
            else:
                reason = "unexpected serial output"
            raise InspectionHold(f"ROM inspection stopped at ROM sync ({reason}).") from None
        raise
    require(not rom.sync_stub_detected)


@contextmanager
def stage(label):
    try:
        yield
    except InspectionHold:
        raise
    except Exception as exc:
        if type(exc).__name__ == "FatalError":
            reason = "esptool FatalError"
        elif isinstance(exc, OSError):
            reason = "I/O failure"
        elif isinstance(exc, (ImportError, AttributeError, TypeError)):
            reason = "dependency or API error"
        else:
            reason = "check failed"
        raise InspectionHold(f"ROM inspection stopped at {label} ({reason}).") from None


def crc(data):
    return zlib.crc32(data, 0xffffffff)


def decode_nvs(nvs):
    """Validate and return the active namespaces and records."""
    require(len(nvs) == 0x5000)
    namespaces = {}
    values = {}
    for start in range(0, len(nvs), 4096):
        page = nvs[start:start+4096]
        if page == b"\xff"*4096:
            continue
        require(struct.unpack_from("<I", page)[0] in (0xfffffffe, 0xfffffffc))
        require(crc(page[4:28]) == struct.unpack_from("<I", page, 28)[0])

        def status(index):
            return page[32+index//4] >> (2*(index % 4)) & 3

        i = 0
        while i < 126:
            if status(i) != 2:
                require(status(i) in (0, 3))
                i += 1
                continue
            offset = 64 + i*32
            header = page[offset:offset+32]
            ns, kind, span, chunk, expected = struct.unpack_from("<BBBBI", header)
            require(1 <= span <= 126-i and all(status(j) == 2 for j in range(i, i+span)))
            require(crc(header[:4]+header[8:]) == expected)
            name = header[8:24].split(b"\0")[0]
            value = header[24:]
            if not ns:
                require(kind == 1 and value[0] not in namespaces and name not in namespaces.values())
                namespaces[value[0]] = name
            else:
                if kind == 0x42:
                    length = struct.unpack_from("<H", value)[0]
                    require(length <= (span-1)*32)
                    value = page[offset+32:offset+32+length]
                    require(crc(value) == struct.unpack_from("<I", header, 28)[0])
                require((ns, name, kind, chunk) not in values)
                values[ns, name, kind, chunk] = value
            i += span

    records = {(name, kind, chunk): value for (ns, name, kind, chunk), value in values.items()
               if namespaces[ns] == b"fireguard3"}
    return namespaces, records


def enrolled_pair(nvs, key):
    """Validate the three single-chunk blobs. Caller must enforce the phase floor."""
    _, records = decode_nvs(nvs)
    require(len(records) == 6)

    def blob(name):
        index, = [v for (k, kind, _), v in records.items() if k == name and kind == 0x48]
        length, count, chunk = struct.unpack_from("<IBB", index)
        value = records[name, 0x42, chunk]
        require(len(value) == length and count == 1)
        return value

    require(blob(b"complete") == b"\x01" and hmac.compare_digest(blob(b"auth"), key))
    floor, inverse = struct.unpack("<QQ", blob(b"floor"))
    require(floor < 2**64-1 and floor ^ inverse == 2**64-1)
    return floor, inverse


def read_floor(nvs, key):
    floor, inverse = enrolled_pair(nvs, key)
    require(floor > 0)
    return floor, inverse


def save_record(path, data):
    buf = c.create_string_buffer(data)
    source = _Blob(len(data), c.addressof(buf))
    result = _Blob()
    require(c.windll.crypt32.CryptProtectData(c.byref(source), None, None, None, None, 1, c.byref(result)))
    try:
        with path.open("xb") as f:
            f.write(c.string_at(result.data, result.size))
            f.flush()
            os.fsync(f.fileno())
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(result.data))
    require(_Protected(path).read_bytes() == data)


def station(root):
    identities = json.loads(_Protected(root.parent/"C3C-identities.dpapi").read_bytes().decode("utf-8-sig"))
    mac = identities["ESP1"]["station_mac"].lower()
    require(mac == json.loads((root/"plan.json").read_bytes())["stations"][0]["mac"].lower())
    return mac


def reconcile(port):
    private = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
    root = private/"C3D-ESP1"
    stage = root/"release-01"
    working = root/"working"
    ledger = working/"section1-before-capture.dpapi"
    require(not any(p.is_junction() or p.is_symlink() for p in
                    (private, root, stage, working, root/"pin", root/"bundle", ledger)))
    require(not ledger.exists() and not any(working.glob("section1-fg3.sqlite*")))
    binding, keys = registration(root)
    mac = station(root)
    image = (stage/"build-Room1/Room1.ino.bin").read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    require(len(image) == 924208 and digest == json.loads((stage/"Room1.verified.json").read_bytes())["sha256"].lower()
            and digest in (stage/"C3E-final.md").read_text(encoding="utf8").lower())
    with manual_rom(private, port, mac) as rom:
        floor, inverse = inspect_rom(rom, mac, image, keys[binding.rooms[0]])
    save_record(ledger, encode(dict(binding=binding.public(), floor=floor, inverse=inverse)).encode())
    require(first_generation(root, binding) == floor+1)
    return floor


@contextmanager
def manual_rom(private, port, mac):
    # Use the same private release tool installation as deployment.
    sys.path.insert(0, str(private/"backups/C3F1-D-20261220-162801-9457c740/tools"))
    with stage("esptool import/version"):
        import esptool
        from esptool.targets.esp32 import ESP32ROM
        require(esptool.__version__ == "5.0.0")
    with stage("USB selection"):
        require([p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x10c4, 0xea60)] == [port])
    with stage("serial open"):
        device = serial.Serial(port=None, baudrate=115200, timeout=.3, write_timeout=1)
        device.dtr = device.rts = False
        device.port = port
        device.open()
    try:
        with stage("ROM loader initialization"):
            rom = ESP32ROM(device, 115200)
            rom.flush_input()
        with stage("ROM sync"):
            sync_rom(rom, device)
        verify_rom(rom, mac, esptool)
        yield rom
    finally:
        with stage("serial close"):
            device.close()


def verify_rom(rom, mac, esptool):
    """Common post-sync guards for the registered 4 MiB ESP32 boards."""
    with stage("station identity"):
        require(bytes(rom.read_mac()).hex(":") == mac)
    with stage("chip revision"):
        require(rom.get_chip_revision() == 301 and "ESP32-D0WD-V3" in rom.get_chip_description())
    with stage("security flags"):
        require(not rom.get_flash_encryption_enabled() and not rom.get_secure_boot_enabled()
                and not rom.secure_download_mode)
    with stage("flash attach"):
        esptool.attach_flash(rom)
    with stage("flash ID"):
        require((rom.flash_id() >> 16) & 255 == 22)
    with stage("flash parameters"):
        rom.flash_set_parameters(4194304)


def inspect_rom(rom, mac, image, key):
    with stage("pre-read identity"):
        require(bytes(rom.read_mac()).hex(":") == mac)
    with stage("application digest"):
        require(rom.flash_md5sum(0x10000, len(image)).lower() == hashlib.md5(image).hexdigest())
    with stage("NVS read"):
        nvs = rom.read_flash(0x9000, 0x5000)
        require(len(nvs) == 0x5000)
    with stage("NVS digest"):
        require(rom.flash_md5sum(0x9000, len(nvs)).lower() == hashlib.md5(nvs).hexdigest())
    with stage("protected NVS validation"):
        floor = read_floor(nvs, key)
    with stage("post-read identity"):
        require(bytes(rom.read_mac()).hex(":") == mac)
    return floor


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual-rom-port", required=True)
    args = parser.parse_args()
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            current = reconcile(args.manual_rom_port)
    except (Exception, KeyboardInterrupt):
        sys.exit("HOLD. No automatic retry. Reconcile the board, registration and ledger privately.")
    print(f"Confirmed floor {current}. Unplug ESP1 now. Next single boot must reserve {current+1}.")
