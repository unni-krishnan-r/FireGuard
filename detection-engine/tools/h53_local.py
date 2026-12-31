"""One-shot host components for rehearsal. No port opening, flashing, reset or cloud client.

The fixture operator owns the verified ROM connection, device custody, backup,
power and owner approvals. The H5.3-G draft is not a release. There is no
live CLI. Exercise only with disposable inputs until separately released.
"""
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from functools import wraps
import hashlib
import io
import os
from pathlib import Path
import time
from typing import Callable

from detection_engine.contract import Kind
from detection_engine.delivery import encode, fingerprint
from detection_engine.fg3_receipts import LocalViewerRuntime
from detection_engine.runtime import Config
import generation_recovery as recovery
from h53_recovery import Candidate, FLOOR, MANIFEST
from room_monitor import consume
from section1_fixture import EnrollmentFixture
from section1_reservation import InspectionHold, inspect_rom, require, verify_rom


class RekeyFixture(EnrollmentFixture):
    greeting = b"FG3 REKEY WAIT\r\n"
    acknowledgement = b"FG3 REKEY STORED\r\n"
    prefix = b"FG3R"


@contextmanager
def _private_stage(label):
    # Transport exceptions may contain a packet, device identity or key.
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        try:
            yield
        except Exception:
            raise InspectionHold(f"H5.3-H hold at {label}. Preserve evidence. Do not retry.") from None


def _inspect(rom, tool, profile, image, key):
    # Already synchronized by the supervised fixture, without a stub.
    require(not rom.IS_STUB and not rom.sync_stub_detected)
    verify_rom(rom, profile.station, tool)
    for start, end in ((0, 0x9000), (0xe000, 0x10000)):
        require(rom.flash_md5sum(start, end-start).lower()
                == hashlib.md5(profile.layout[start:end]).hexdigest())
    floor, inverse = inspect_rom(rom, profile.station, image, key)
    require(floor == FLOOR and floor ^ inverse == recovery.MAX)


def _send(fixture, key):
    packet = bytearray(fixture.prefix)
    try:
        require(fixture.readline() == fixture.greeting)
        packet.extend(key)
        require(fixture.write(packet) == len(packet))
        require(fixture.readline() == fixture.acknowledgement and not fixture.port.in_waiting)
    finally:
        packet[:] = bytes(len(packet))


def _preserve(operation):
    @wraps(operation)
    def checked(self, *args, **kwargs):
        try:
            return operation(self, *args, **kwargs)
        finally:
            with _private_stage("predecessor comparison"):
                self._unchanged()
    return checked


@dataclass(frozen=True)
class Replacement:
    """A new, private run directory per sealed acquisition. Never an old working directory."""
    profile: Candidate
    parent: Path
    snapshot: Callable[[], recovery.State]

    @property
    def directory(self):
        return recovery.regular(self.parent)/self.profile.local.acquisition_id

    def _unchanged(self):
        require(self.snapshot() == self.profile.predecessor)

    def _evidence(self, stage):
        p = self.profile
        return dict(stage=stage, manifest=MANIFEST, local=p.local.public(), floor=FLOOR,
                    predecessor=p.predecessor.chain, history="unresolved",
                    prior_local=p.predecessor.local.digest, prior_wireless=p.predecessor.wireless.digest,
                    candidate=fingerprint(p.key.hex()))

    def _mark(self, name):
        self._unchanged()
        path = recovery.regular(self.directory/(name+".dpapi"))
        require(not path.exists())
        recovery.save_record(path, encode(self._evidence(name)).encode())
        self._check(name)

    def _check(self, name):
        self.profile.check()
        recovery.regular(self.directory)
        require(recovery.protected(self.directory/(name+".dpapi")) == self._evidence(name))

    @_preserve
    def transfer_once(self, rom, tool, port, *, approved, independent_floor, prompt_boot):
        """Operator-controlled fixture. The attempt is consumed even on a lost acknowledgement."""
        p = self.profile
        with _private_stage("transition precheck"):
            p.check()
            require(approved is True and rom._port is port and port.is_open)
            require(not port.dtr and not port.rts and not port.in_waiting)
            require(type(independent_floor) is int and independent_floor == FLOOR)
            require(not self.directory.exists())
            self._unchanged()
            _inspect(rom, tool, p, p.transition, p.prior_key)
            require(not port.dtr and not port.rts and not port.in_waiting)
            # The bench ROM loader uses a one-second write timeout. Restrict
            # both directions for the one-shot fixture on the same handle.
            for field in ("timeout", "write_timeout"):
                value = getattr(port, field)
                require(0 < value <= 1)
                if value > .25:
                    setattr(port, field, .25)
            fixture = RekeyFixture(port)
            recovery.regular(self.directory.parent)
            self.directory.mkdir(mode=0o700, exist_ok=False)
            self._mark("attempt")
        # A supervised manual boot on this same physical connection. No serial
        # data, automatic reset, port change or interactive key entry here.
        require(prompt_boot() is True)
        with _private_stage("one-shot transfer"):
            require(rom._port is port and port.is_open and not port.dtr and not port.rts)
            require(0 < port.timeout <= .25 and 0 < port.write_timeout <= .25)
            self._unchanged()
            _send(fixture, p.key)
            self._mark("acknowledged")

    @_preserve
    def verify_transition(self, rom, tool):
        with _private_stage("credential readback"):
            self._unchanged()
            self._check("attempt")
            self._check("acknowledged")
            _inspect(rom, tool, self.profile, self.profile.transition, self.profile.key)
            self._mark("readback")

    @_preserve
    def first_local(self, rom, tool, *, independent_floor, approve, stream, report=None, viewer=None):
        """Caller holds site lock and manages the isolated gateway and supervised power.

        stream(rt, origin) supplies the existing MainUnit-framed local input path.
        viewer(rt) can provide the existing loopback dashboard context.
        The first session is single-use. No retry, resume or publishing fallback.
        """
        p = self.profile
        with _private_stage("producer verification"):
            self._unchanged()
            for name in ("attempt", "acknowledged", "readback"):
                self._check(name)
            require(type(independent_floor) is int and independent_floor == FLOOR)
            require(not any(self.directory.glob("section1-fg3.*"))
                    and not (self.directory/"first-local.dpapi").exists())
            _inspect(rom, tool, p, p.producer, p.key)
        start = time.monotonic()
        phrase = f"APPROVE NEW LOCAL {p.room} {FLOOR+1} {p.local.acquisition_id}"
        require(approve(phrase) == phrase and time.monotonic()-start <= 120)
        with _private_stage("producer recheck"):
            _inspect(rom, tool, p, p.producer, p.key)
            require(time.monotonic()-start <= 180)
            self._mark("first-local")
        deadline = time.monotonic() + 300
        db = self.directory/"section1-fg3.sqlite"
        origin = time.time()
        with db.with_suffix(".origin").open("x", encoding="ascii") as anchor:
            anchor.write(str(origin))
            anchor.flush()
            os.fsync(anchor.fileno())
        require(not any(self.directory.glob("section1-fg3.sqlite*")))
        cfg = Config(binding=p.local, database=db, continuity=True, telemetry_every=1,
                     retries=0, timeout=.25)
        with LocalViewerRuntime(cfg, {p.room: p.key}) as rt:
            require(rt.store.session == 1 and not rt.gate.heads and not rt.store.unresolved(p.room))
            self._unchanged()
            rt.gateway_link = "Waiting for MainUnit"
            with (viewer(rt) if viewer else nullcontext((None, None))) as (_, update):
                source = iter(stream(rt, time.time()-origin))
                try:
                    consume(rt, self._guarded(rt, source), FLOOR+1, update, report=report,
                            peer=p.predecessor.wireless.head, approval_until=deadline)
                    require(rt.counts["fg3_verified"] > 0 and rt.gate.heads[p.room].generation == FLOOR+1)
                finally:
                    if hasattr(source, "close"):
                        source.close()

    def _guarded(self, rt, source):
        for item in source:
            if item.event and item.event.kind == Kind.DISCONNECT:
                raise InspectionHold("H5.3-H hold. Gateway disconnected.")
            yield item
            # Check before the input path can collect a challenge.
            pending = rt.gate.pending.get(self.profile.room)
            if pending and pending.sample.cursor.boot == self.profile.predecessor.local.head.boot:
                rt._interrupt(self.profile.room, "unverified")
                raise InspectionHold("H5.3-H hold. Prior local boot collision.")
