"""One-shot adapter for prepare_initial.transfer_once. No port discovery or opening.

Only attach to an independently identified, isolated, already-open fixture.
Control lines and the supervised boot belong to the fixture operator.
"""
import re
from time import monotonic


_BOOT = re.compile(
    rb"(?:ets Jul 29 2019 12:21:46|"
    rb"rst:0x1 \(POWERON_RESET\),boot:0x[0-9a-f]+ \(SPI_FAST_FLASH_BOOT\)|"
    rb"configsip: [0-9]+, SPIWP:0x[0-9a-f]+|"
    rb"clk_drv:0x[0-9a-f]+(?:,(?:q|d|cs0|hd|wp)_drv:0x[0-9a-f]+){5}|"
    rb"mode:(?:DIO|QIO), clock div:[1-9]|load:0x[0-9a-f]{8},len:[0-9]+|"
    rb"ho [0-9]+ tail [0-9]+ room [0-9]+|entry 0x[0-9a-f]{8}|)\r?\n")


class EnrollmentFixture:
    greeting = b"FG3 WAIT\r\n"
    acknowledgement = b"FG3 STORED\r\n"
    prefix = b"FG3I"

    def __init__(self, port):
        if (not port.is_open or port.baudrate != 115200 or port.bytesize != 8 or
                port.parity != "N" or port.stopbits != 1 or port.xonxoff or port.rtscts or
                port.dsrdtr or not 0 < (port.timeout or 0) <= .25 or
                not 0 < (port.write_timeout or 0) <= .25 or port.in_waiting):
            raise ValueError("fixture not ready")
        self.port = port
        self.phase = "boot"
        self.until = monotonic() + 30

    def readline(self):
        phase, self.phase = self.phase, "hold"
        if phase not in ("boot", "ack"):
            return b""
        line = bytearray()
        count = 0
        while monotonic() < self.until and count < 24 and len(line) < 128:
            data = self.port.read(1)
            if not data:
                continue
            line.extend(data)
            if data != b"\n":
                continue
            if phase == "ack":
                return self.acknowledgement if line == self.acknowledgement else b""
            if line == self.greeting:
                self.phase = "ready"
                self.until = monotonic() + 1
                return self.greeting
            if not _BOOT.fullmatch(line):
                return b""
            count += 1
            line.clear()
        return b""

    def write(self, packet):
        ready, self.phase = self.phase == "ready", "hold"
        if (not ready or monotonic() >= self.until or len(packet) != 36 or
                packet[:4] != self.prefix or self.port.in_waiting):
            return 0
        # transfer_once suppresses transport diagnostics and wipes its mutable frame.
        written = self.port.write(packet)
        if written == 36:
            self.phase = "ack"
            self.until = monotonic() + 5
        return written
