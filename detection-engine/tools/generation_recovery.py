"""Supervised local handoff for the existing two-checkpoint C3D-ESP1 site.

No reusable generation override. Only the process holding the site lock, after
two ROM checks and explicit approval, may expect the next single reservation.
"""
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass, replace
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import time

from detection_engine.binding import Binding
from detection_engine.delivery import encode, fingerprint
from detection_engine.fg3_receipts import CommissionedRuntime, LocalViewerRuntime
from detection_engine.monitor import Monitor
from detection_engine.proof import Cursor
from detection_engine.runtime import Config
from prepare_fg3 import _unique
from section1_capture import _Protected, first_generation, registration
from section1_reservation import inspect_rom, manual_rom, require, save_record, stage, station

# Public fingerprints of the guarded auto-channel-01 application and its
# bootloader/partition/OTA selection ranges (never NVS or a merged image).
APP = "ad1119ff1f2443227c7feebaa496cbd7668e148d1967fb4d5641de0345cd4203"
GATEWAY_APP = "7a091de2bdbc546166ab951a7115954143ec0e68e0763be620486ba1ef1f9aff"
LAYOUT = "d1a5133c8f774e877fccbbb3efbfe210fb501aad124319713807e87abf45a536"
MAX = 2**64-1
# Last authenticated commissioned cursor verified during the H4.15 handover.
# This is a rollback bound, never a candidate for a new reservation.
DAY3 = (6, 726)


def regular(path):
    require(not path.is_symlink() and not path.is_junction())
    return path


@contextmanager
def owner(root):
    # Reserve a byte beyond EOF on the existing plan checksum. No marker
    # creation, stale lock removal, or writes, even for --check-state.
    for path in (root.parent, root, root/"working", root/"bundle", root/"pin"):
        regular(path)
    with regular(root/"plan.sha256").open("rb") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(65536)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


@dataclass(frozen=True)
class Checkpoint:
    head: Cursor | None
    session: int
    incident: bool
    pending: int
    digest: str

    def summary(self):
        return dict(generation=self.head.generation if self.head else None,
                    sequence=self.head.seq if self.head else None,
                    incident_active=self.incident, pending=self.pending)


def checkpoint(work, binding, keys):
    runtime = CommissionedRuntime if binding.destination else LocalViewerRuntime
    db = regular(work/("commissioned-fg3.sqlite" if binding.destination else "section1-fg3.sqlite"))
    for suffix in ("-wal", "-journal", "-shm"):
        regular(Path(str(db)+suffix))
    anchor = regular(db.with_suffix(".origin")).read_bytes()
    elapsed = time.time()-float(anchor)
    require(math.isfinite(elapsed) and elapsed >= 0)
    cfg = Config(binding=binding, database=db, continuity=True, telemetry_every=1)
    monitor = Monitor(cfg.settings)
    room, = binding.rooms
    policy = (cfg.mode, cfg.review_policy, None, cfg.telemetry_every)
    with closing(runtime._proof_store(db, monitor, cfg.outbox_limit, binding=binding, keys=keys,
                                     policy=policy, inspect_only=True)) as store:
        state = monitor.rooms[binding.source, room]
        require(elapsed > state.clock and not store.unresolved(room)
                and store.reference_state[room] not in ("clock_rollback", "invalid"))
        count, = store.db.execute("SELECT count(*) FROM pending").fetchone()
        with db.open("rb") as src:
            digest = hashlib.file_digest(src, "sha256")
        digest.update(anchor)
        return Checkpoint(store.heads.get(room), store.session, bool(state.incident or state.recovery.link),
                          count, digest.hexdigest())


def protected(path):
    return json.loads(_Protected(regular(path)).read_bytes(), object_pairs_hook=_unique)


@dataclass(frozen=True)
class State:
    local: Checkpoint
    wireless: Checkpoint
    pinned: Binding
    identity: str
    first: int
    floor: int
    records: int
    chain: str
    transfers: int = 0

    def minimum(self):
        return max(self.floor, self.first-1, self.wireless.head.generation,
                   self.local.head.generation if self.local.head else 0)

    def resume(self, commissioned):
        # Never take the other profile's head as an expectation.
        current, peer = (self.wireless, self.local) if commissioned else (self.local, self.wireless)
        if ((self.transfers and not commissioned) or not current.head or current.head.generation <= self.floor or peer.incident
                or peer.head and current.head.generation <= peer.head.generation):
            raise ValueError("supervised reservation required")
        return current.head.generation


def snapshot(root, local, keys):
    work = root/"working"
    # A commissioned witness owns the receiver exclusively, even mid-enrollment.
    require(not any(work.glob("fg4-*")))
    require(registration(root) == (local, keys))
    plan = json.loads(regular(root.parent/"commission.json").read_bytes(), object_pairs_hook=_unique)
    pinned = Binding.parse(encode(plan["binding"]))
    require(pinned.destination and pinned.relay and replace(pinned, destination=None, relay=None) == local)
    first = first_generation(root, local)
    # Historical records are prerequisites for this site, never advance permits.
    old = protected(work/"section1-floor-2.dpapi")
    boot = protected(work/"section2-confirmed-boot-6.dpapi")
    require(old == dict(binding=local.public(), floor=2, inverse=MAX-2)
            and type(old["floor"]) is type(old["inverse"]) is int
            and set(boot) == {"binding", "prior", "prior_seq", "expected", "reason"}
            and boot["binding"] == local.public() and isinstance(boot["reason"], str) and boot["reason"].strip()
            and type(boot["prior_seq"]) is int and 0 < boot["prior_seq"] < 2**32
            and type(boot["prior"]) is type(boot["expected"]) is int
            and first == boot["prior"] and boot["expected"] == first+1 == DAY3[0])
    usb = checkpoint(work, local, keys)
    radio = checkpoint(work, pinned, keys)
    transfers = sorted(work.glob("wireless-restart-*"))
    require(radio.head and (transfers or (radio.head.generation == DAY3[0] and radio.head.seq >= DAY3[1])))
    # The first protected transfer freezes the exact legacy radio digest. All
    # local records must still chain to it. The local store then stays frozen.
    legacy = protected(transfers[0])["wireless"] if transfers else radio.digest
    require(not usb.head or (usb.head.generation != radio.head.generation and usb.head.boot != radio.head.boot))
    identity = fingerprint(encode([station(root), pinned.public(), old, boot, APP, LAYOUT]))
    chain = identity
    floor = session = 0
    records = sorted(work.glob("local-restart-*"))
    for n, path in enumerate(records, 1):
        require(path.name == f"local-restart-{n:08d}.dpapi")
        row = protected(path)
        require(set(row) == {"previous", "local", "session", "wireless", "floor", "expected"}
                and row["previous"] == chain and row["wireless"] == legacy
                and type(row["floor"]) is type(row["expected"]) is int
                and max(floor, DAY3[0]) <= row["floor"] < MAX
                and row["expected"] == row["floor"]+1
                and type(row["session"]) is int and session <= row["session"] <= usb.session
                and (row["session"] < usb.session or row["local"] == usb.digest))
        floor = row["floor"]
        session = row["session"]
        chain = fingerprint(encode(row))
    # An inspected floor is a fence, not permission to reuse a pending approval.
    require(not usb.head or (records and DAY3[0] < usb.head.generation <= floor+1))
    last_session = 0
    minimum = max(DAY3[0], usb.head.generation if usb.head else 0)
    for n,path in enumerate(transfers,1):
        require(path.name == f"wireless-restart-{n:08d}.dpapi")
        row = protected(path)
        require(set(row)=={"previous","local","session","wireless","floor","expected","prior","seq","profile"}
                and row["previous"]==chain and row["profile"]=="wireless" and row["local"]==usb.digest
                and all(type(row[k]) is int for k in ("session","floor","expected","prior","seq"))
                and last_session <= row["session"] <= radio.session
                and (row["session"] < radio.session or row["wireless"]==radio.digest)
                and (n!=1 or (row["prior"]==DAY3[0] and row["seq"]>=DAY3[1]))
                and (n==1 or row["prior"] in (prior,floor+1))
                and (n==1 or row["prior"]>prior or row["seq"]>=seq)
                and max(minimum,floor,row["prior"]) <= row["floor"] < MAX
                and row["expected"]==row["floor"]+1)
        last_session, prior, seq, floor = (row[k] for k in ("session","prior","seq","floor"))
        chain = fingerprint(encode(row))
    if transfers:
        require(not usb.incident and (radio.head.generation==floor+1 or
                (radio.head.generation,radio.head.seq)==(prior,seq)))
    return State(usb, radio, pinned, identity, first, floor, len(records), chain, len(transfers))


def release(root):
    stage = regular(root.parent/"auto-channel-01")
    build = regular(stage/"build-Room1")
    guard = json.loads(regular(build/"deployment-guard.json").read_bytes(), object_pairs_hook=_unique)
    image = regular(build/"Room1.ino.bin").read_bytes()
    merged = regular(build/"Room1.ino.merged.bin").read_bytes()
    require(len(image) == 924992 and hashlib.sha256(image).hexdigest() == guard["sha256"].lower() == APP
            and regular(regular(stage/"Room1")/"EnrollmentPin.h").read_bytes()
            == regular(root/"pin/EnrollmentPin.h").read_bytes()
            and hashlib.sha256(merged[:0x9000]+merged[0xe000:0x10000]).hexdigest() == LAYOUT)
    return image, merged


def gateway_release(root):
    build = regular(regular(root.parent/"auto-channel-01")/"build-MainUnit")
    image = regular(build/"MainUnit.ino.bin").read_bytes()
    merged = regular(build/"MainUnit.ino.merged.bin").read_bytes()
    guard = json.loads(regular(build/"deployment-guard.json").read_bytes(), object_pairs_hook=_unique)
    require(len(image)==1067840 and hashlib.sha256(image).hexdigest()==guard["sha256"].lower()==GATEWAY_APP
            and hashlib.sha256(merged[:0x9000]+merged[0xe000:0x10000]).hexdigest()==LAYOUT)
    return image, merged


def inspect_gateway(rom, mac, image, merged):
    # MainUnit forwards Room1 reservations. It has no independent FG3 generation.
    with stage("gateway identity and pinned application"):
        require(bytes(rom.read_mac()).hex(":")==mac)
        for start, data in ((0,merged[:0x9000]),(0xe000,merged[0xe000:0x10000]),(0x10000,image)):
            require(rom.flash_md5sum(start,len(data)).lower()==hashlib.md5(data).hexdigest())
        require(bytes(rom.read_mac()).hex(":")==mac)


def gateway_inputs(root):
    identities = json.loads(_Protected(root.parent/"C3C-identities.dpapi").read_bytes().decode("utf-8-sig"))
    mac = identities["ESP-M"]["station_mac"].lower()
    require(mac==json.loads(regular(root/"plan.json").read_bytes(),object_pairs_hook=_unique)["gateway"]["mac"].lower())
    image, merged = gateway_release(root)
    return mac, image, merged


def diagnose_gateway(root, local, keys, before, port):
    require(sys.stdin.isatty())
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        mac, image, merged = gateway_inputs(root)
        with manual_rom(root.parent, port, mac) as rom:
            inspect_gateway(rom, mac, image, merged)
    require(snapshot(root,local,keys)==before)
    print("ESP-M ROM identity, layout and pinned application verified. No flash or reset.")


def inspect_device(root, rom, key):
    with stage("staged build validation"):
        image, merged = release(root)
    for label, start, end in (("bootloader/partition digest", 0, 0x9000),
                              ("OTA selection digest", 0xe000, 0x10000)):
        with stage(label):
            require(rom.flash_md5sum(start, end-start).lower() == hashlib.md5(merged[start:end]).hexdigest())
    floor, inverse = inspect_rom(rom, station(root), image, key)
    require(0 < floor < MAX and floor ^ inverse == MAX)
    return floor


def diagnose(root, local, keys, before, port):
    """Single manual-ROM inspection. Never issue an approval or launch a receiver."""
    require(sys.stdin.isatty())
    room, = local.rooms
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        with manual_rom(root.parent, port, station(root)) as rom:
            floor = inspect_device(root, rom, keys[room])
    with stage("host lower bound and snapshot"):
        require(before.minimum() <= floor < MAX and snapshot(root, local, keys) == before)
    print(f"ROM inspection passed. Observed floor {floor}. No recovery authorized.")


def authorize(root, local, keys, before, port, *, mounted=False, wireless=False):
    require(sys.stdin.isatty() and not before.wireless.incident)
    require((wireless and mounted and not before.local.incident) or (not wireless and not before.transfers))
    room, = local.rooms
    print(f"Trusted minimum {before.minimum()}. Check the independent reservation log.")
    minimum = input("Exact independently recorded inspected floor (decimal): " if mounted else
                    "Highest independently trusted reservation (decimal): ")
    require(minimum.isascii() and minimum.isdecimal() and before.minimum() <= int(minimum) < MAX)
    # Do not log esptool output, including exception context or raw reads.
    console = sys.stdout
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        with manual_rom(root.parent, port, station(root)) as rom:
            floor = inspect_device(root, rom, keys[room])
            if mounted and floor != int(minimum):
                raise ValueError("inspected floor changed")
            require(floor >= int(minimum))
            started = time.monotonic()
            approval = f"APPROVE ESP1 {room} {floor+1}"
            profile = "wireless" if wireless else "local"
            if wireless:
                approval += " WIRELESS "+before.pinned.destination
            print(f"Confirmed ROM floor {floor}. One {profile} boot only. Type {approval}", file=console, flush=True)
            require(input() == approval and time.monotonic()-started <= 120)
            require(inspect_device(root, rom, keys[room]) == floor)
    require(snapshot(root, local, keys) == before and time.monotonic()-started <= 180)
    record = dict(previous=before.chain, local=before.local.digest, session=before.local.session,
                  wireless=before.wireless.digest, floor=floor, expected=floor+1)
    path = root/"working"/f"local-restart-{before.records+1:08d}.dpapi"
    if wireless:
        record.update(profile="wireless",session=before.wireless.session,
                      prior=before.wireless.head.generation,seq=before.wireless.head.seq)
        path = root/"working"/f"wireless-restart-{before.transfers+1:08d}.dpapi"
    save_record(regular(path), encode(record).encode())
    after = snapshot(root, local, keys)
    require(after == replace(before, floor=floor, records=before.records+int(not wireless),
                             transfers=before.transfers+int(wireless),chain=fingerprint(encode(record))))
    return after
