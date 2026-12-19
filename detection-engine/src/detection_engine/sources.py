"""Byte sources for the common ingestion pipeline."""
from collections.abc import Callable, Iterator
from math import isfinite
from random import Random
import time

import serial

from .contract import MOD, ROOM

FAULTS = ("normal", "unavailable", "gap", "duplicate", "reorder",
          "restart", "malformed", "disconnect", "invalid")
ROOMS = ("B1-F1-R101", "B1-F1-R102")


def serial_chunks(port: str, baud: int = 115200, timeout: float = 1.0,
                  retries: int = 3, delay: float = 0.5,
                  opener: Callable = serial.Serial, *, heartbeat: bool = False,
                  status: Callable | None = None, outbound=None) -> Iterator[bytes | None]:
    """Finite lifetime retry budget. Close generator when stopping early."""
    if not port or baud <= 0 or timeout <= 0 or delay < 0 or retries < 0:
        raise ValueError("invalid serial configuration")
    if not isfinite(timeout) or not isfinite(delay):
        raise ValueError("non-finite serial timing")
    for attempt in range(retries + 1):
        reason = "closed"
        opened = False
        try:
            options = {"write_timeout": .25} if outbound else {}
            with opener(port=port, baudrate=baud, timeout=timeout, **options) as device:
                opened = True
                if status:
                    status("connected")
                while device.is_open:
                    started = time.monotonic()
                    size = min(256, max(1, device.in_waiting)) if outbound else 256
                    chunk = device.read(size)
                    if not chunk:
                        # Some injected drivers return empty reads immediately.
                        # Avoid a spin without double-waiting after a blocking read.
                        remaining = min(timeout, .05) - (time.monotonic() - started)
                        if remaining > 0:
                            time.sleep(remaining)
                    if chunk or heartbeat:  # b'' means timeout, not an end of line
                        yield chunk
                        if outbound:
                            for wire in outbound():
                                if device.write(wire) != len(wire):
                                    raise OSError("incomplete challenge")
        except PermissionError:
            reason = "permission_denied"
        except OSError:  # includes pyserial SerialException
            reason = "read_failed" if opened else "open_failed"
        if status:
            status(reason)
        yield None
        if attempt < retries:
            time.sleep(delay)


def simulate(rooms: tuple[str, ...] = ROOMS, seed: int = 42, cycles: int = 12,
             interval: float = 2.0, realtime: bool = False,
             scenario: str = "mixed") -> Iterator[bytes | None]:
    """Emit post-warm-up synthetic records. Mixed faults affect the first room."""
    if not rooms or len(set(rooms)) != len(rooms) or any(
        not ROOM.fullmatch(r) or len(r) > 15 for r in rooms
    ):
        raise ValueError("expected distinct firmware room identifiers")
    if cycles < 1 or not isfinite(interval) or interval <= 0:
        raise ValueError("invalid simulation timing")
    if scenario not in (*FAULTS, "mixed"):
        raise ValueError("unknown scenario")
    rng = Random(seed)
    sequence = dict.fromkeys(rooms, 300)
    restart_tick: int | None = None
    schedule = {i: fault for i, fault in enumerate(FAULTS[1:], 1)}
    for tick in range(cycles):
        if realtime and tick:
            time.sleep(interval)
        fault = schedule.get(tick, "normal") if scenario == "mixed" else (
            scenario if tick == 1 else "normal")
        for room in rooms:
            mode = fault if room == rooms[0] else "normal"
            sequence[room] = (sequence[room] + 1) % MOD
            if mode == "gap":
                continue
            if mode == "restart":
                sequence[room] = 1
                restart_tick = tick
            temp = f"{rng.uniform(25, 30):.1f}"
            hum = f"{rng.uniform(55, 70):.1f}"
            gas, flame = rng.randint(250, 350), rng.randint(1600, 1900)
            if mode == "unavailable":
                temp = hum = "nan"
                flame = -1
            warming = (room == rooms[0] and restart_tick is not None
                       and (tick - restart_tick + 1) * interval < 600)
            if mode == "unavailable" or warming:
                gas = -1
            if mode == "invalid":
                gas = 4096
            payload = f"{temp},{hum},{gas},{flame}\n"
            prefix = f"DATA,{room},"
            line = f"{prefix}{sequence[room]},{payload}".encode("ascii")
            if mode == "malformed":
                yield b"DATA,broken\n"
                continue
            if mode == "disconnect":
                yield line[:12]
                yield None
                continue
            if mode == "reorder":
                sequence[room] = (sequence[room] + 1) % MOD
                yield f"{prefix}{sequence[room]},{payload}".encode("ascii")
            yield line
            if mode == "duplicate":
                yield line
