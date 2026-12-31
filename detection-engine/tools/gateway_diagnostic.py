"""Isolated ESP-M (H5.3-B) or ESP1 (H5.3-C). One handle, no software reset or stub."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from importlib.util import find_spec
import io
from pathlib import Path
import re
import sys
import time

import serial
from serial.tools import list_ports

import generation_recovery as recovery
from section1_reservation import InspectionHold, require, stage, verify_rom


# A complete, single classic ESP32 EN-reset transcript. GPIO0 and GPIO2
# must both be low. Do not infer ROM entry from a substring or a quiet UART.
DOWNLOAD = re.compile(
    rb"(?:ets (?:Jul 29 2019 12:21:46|Jun  8 2016 00:22:57)\n+)?"
    rb"rst:0x1 \(POWERON_RESET\),boot:0x([0-9a-fA-F]{1,2}) "
    rb"\(DOWNLOAD_BOOT\(UART0/UART1/SDIO_REI_REO_V2\)\)\nwaiting for download\n"
)
APPLICATION = (b"SPI_FAST_FLASH_BOOT", b"SPI_FLASH_BOOT", b"[INIT]", b"[SYSTEM]",
               b"[RX]", b"[WIFI]", b"[ERROR]", b"DATA3,", b"[DHT22]", b"[TX]", b"[RADIO]")


def adapter():
    with stage("sole CP210x selection"):
        port, = (p for p in list_ports.comports() if (p.vid, p.pid) == (0x10c4, 0xea60))
        require(re.fullmatch(r"COM[1-9][0-9]{0,3}", port.device))
        return port.device, port.serial_number, port.location


def loader(private):
    tools = private/"backups/C3F1-D-20261220-162801-9457c740/tools"
    with stage("private esptool installation"):
        package = (tools/"esptool").resolve(strict=True)
        sys.path.insert(0, str(tools))
        try:
            require(Path(find_spec("esptool").origin).resolve() == package/"__init__.py")
            import esptool
            from esptool.targets import esp32
            require(esptool.__version__ == "5.0.0" and serial.VERSION == "3.5")
            require(Path(esp32.__file__).resolve() == package/"targets/esp32.py")
            return esptool, esp32.ESP32ROM
        finally:
            sys.path.pop(0)


class BenchSerial(serial.Serial):
    """Bound even a continuous stream without a terminating SLIP delimiter."""
    deadline = None
    received = 0

    def read(self, size=1):
        if self.deadline is not None:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise InspectionHold("Hold. ROM communication deadline exceeded.")
            if self.timeout is None or self.timeout > remaining:
                self.timeout = remaining
            # ROM replies, including ESP1's 64-byte NVS blocks, are small.
            # Don't let the SLIP generator hide bytes after a complete frame.
            size = min(size, 1)
        chunk = super().read(size)
        self.received += len(chunk)
        return chunk

    def write(self, data):
        if self.deadline is None or time.monotonic() >= self.deadline:
            raise InspectionHold("Hold. Transmission outside the ROM window.")
        count = super().write(data)
        if count != len(data):
            raise InspectionHold("Hold. Incomplete serial write.")
        return count


def listen(device, *, passive):
    end = time.monotonic() + (8 if passive else 20)
    quiet = end
    data = bytearray()
    while time.monotonic() < end:
        chunk = device.read(256)
        if chunk:
            data.extend(chunk)
            if any(marker in data for marker in APPLICATION):
                raise InspectionHold("Hold. Application output detected.")
            if len(data) > 1024:
                raise InspectionHold("Hold. excessive serial output (over 1024 bytes).")
            invalid = re.search(rb"[^\r\n -~]", data)
            if invalid:
                # Report counts only. Reject the entire capture, including any valid-looking suffix.
                count = len(re.findall(rb"[^\r\n -~]", data))
                phase = "passive" if passive else "manual"
                raise InspectionHold(f"Hold. Corrupt {phase} serial output. "
                                     f"{count} non-text bytes in {len(data)} received so far, "
                                     f"first at offset {invalid.start()}.")
            quiet = time.monotonic() + .4
        elif data and time.monotonic() >= quiet:
            match = DOWNLOAD.fullmatch(data.replace(b"\r\n", b"\n").lstrip(b"\n"))
            if not match or int(match[1], 16) & 0x18 or device.in_waiting or time.monotonic() >= end:
                raise InspectionHold("Hold. Ambiguous or incomplete boot evidence.")
            if passive:
                raise InspectionHold("Hold. Unexpected download boot before manual entry.")
            return
    if data:
        raise InspectionHold("Hold. Boot output did not settle in time.")
    if not passive:
        raise InspectionHold("Hold. No serial bytes during manual entry.")


def synchronize(device, base):
    # esptool normally accepts unrelated replies on the seven follow-up reads.
    # Constrain all eight to the ESP32 ROM SYNC response format.
    class BenchROM(base):
        syncing = True

        def read(self):
            packet = super().read()
            if self.syncing and (len(packet) != 12 or packet[:4] != b"\x01\x08\x04\x00"
                                 or packet[4:8] == bytes(4) or packet[8:10] != bytes(2)):
                raise InspectionHold("Hold. Invalid ROM sync response or stub.")
            return packet

    device.deadline = time.monotonic() + 4
    for attempt in range(1, 4):
        # A timeout exhausts esptool's SLIP generator. Recreate only the
        # parser/loader on the already open device. Never flush late bytes.
        rom = BenchROM(device, 115200)
        device.write_timeout = 1
        if device.in_waiting:
            raise InspectionHold("Hold. Unexpected bytes before synchronization.")
        received = device.received
        try:
            rom.sync()
        except Exception as exc:
            if (device.received != received or type(exc).__name__ != "FatalError"
                    or str(exc) != "No serial data received."):
                raise
            if attempt == 3:
                raise InspectionHold("Hold. Download boot confirmed, three silent sync requests.") from None
            time.sleep(.05)
            continue
        require(not rom.sync_stub_detected and not device.in_waiting and time.monotonic() < device.deadline)
        rom.syncing = False
        return rom, attempt


@contextmanager
def session(identity, tool, base, mac):
    with synchronized_connection(identity, base) as rom:
        verify_rom(rom, mac, tool)
        yield rom


@contextmanager
def synchronized_connection(identity, base):
    """One bounded ROM connection. Caller must verify identity before use."""
    with stage("bench serial open"):
        device = BenchSerial(port=None, baudrate=115200, timeout=.1, write_timeout=1,
                             bytesize=8, parity="N", stopbits=1, xonxoff=False, rtscts=False, dsrdtr=False)
        device.dtr = device.rts = False
        device.port = identity[0]
        require(adapter() == identity)
    try:
        with stage("bench serial open"):
            device.open()
        print("Listening for 8 seconds. Do not touch the board.", flush=True)
        with stage("passive observation"):
            listen(device, passive=True)
            require(adapter() == identity and not device.in_waiting)
        print("Passive window silent. NOW hold BOOT, tap and release EN once, then release BOOT. "
              "20 seconds. Do not repeat.", flush=True)
        with stage("manual boot evidence"):
            listen(device, passive=False)
            require(adapter() == identity)
        print("One POWERON_RESET, DOWNLOAD_BOOT and waiting for download observed.", flush=True)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with stage("bench ROM sync"):
                rom, attempt = synchronize(device, base)
        print(f"ROM synchronized on request {attempt}. Checking device identity.", flush=True)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            device.deadline = time.monotonic() + 45
            yield rom
            with stage("final serial check"):
                require(time.monotonic() < device.deadline and not device.in_waiting and adapter() == identity)
    finally:
        with stage("bench serial close"):
            device.close()


def confirm(board):
    if board == "ESP1":
        approval, other = "H5.3-C", "ESP-M"
        print("ESP1 floor inspection only. An application boot can consume a generation.")
    else:
        approval, other = "H5.3-B", "ESP1"
    identity = adapter()
    print(f"Only CP210x: {identity[0]}. {approval} owner approval required. {board} off breadboard, "
          f"USB only, all pins isolated. {other} and sensors off. Close other serial clients.")
    phrase = f"{approval} ISOLATED {board} {identity[0]}"
    if input(f"Type {phrase} to authorize one opening: ") != phrase:
        raise InspectionHold("Hold. Bench isolation or authorization not confirmed.")
    if input("Type ONE MANUAL EN to authorize one reset. Wait for NOW: ") != "ONE MANUAL EN":
        raise InspectionHold("Hold. Manual entry not authorized.")
    return identity


def run(root, local, keys, before, *, board="ESP-M"):
    """Called under the site lock. Never release a floor before close and comparison."""
    try:
        with stage("bench prerequisites"):
            require(board in ("ESP-M", "ESP1") and sys.stdin.isatty() and sys.stdout.isatty())
            require(not before.local.incident and not before.wireless.incident)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                if board == "ESP1":
                    room, = local.rooms
                    key = keys[room]
                    mac = recovery.station(root)
                    # Fail before EN on a broken pin. inspect_device rechecks it in ROM.
                    recovery.release(root)
                else:
                    mac, image, merged = recovery.gateway_inputs(root)
                tool, base = loader(root.parent)
        identity = confirm(board)
        with session(identity, tool, base, mac) as rom:
            if board == "ESP1":
                with stage("ESP1 reservation inspection"):
                    floor = recovery.inspect_device(root, rom, key)
                with stage("host lower bound"):
                    require(before.minimum() <= floor < recovery.MAX)
            else:
                recovery.inspect_gateway(rom, mac, image, merged)
    finally:
        with stage("protected checkpoint comparison"):
            require(recovery.snapshot(root, local, keys) == before)
        print("Protected host checkpoints unchanged.")
    if board == "ESP1":
        print(f"ROM inspection passed. Observed floor {floor}. No recovery authorized.")
    else:
        print("ESP-M ROM identity, layout and pinned application verified. No further action authorized.")
