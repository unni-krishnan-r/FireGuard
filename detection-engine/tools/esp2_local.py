"""H5.3-I, supervised new ESP2 only. One explicit phase per process."""
from contextlib import closing, contextmanager
from getpass import getpass
import hashlib
import os
from pathlib import Path
import secrets
import sys
import time

from detection_engine.contract import Kind
from detection_engine.delivery import encode
from detection_engine.fg3_receipts import LocalViewerRuntime
from detection_engine.local_view import dashboard
from detection_engine.runtime import Config
import esp2_release as release
from esp2_release import APP, BOARD, END, NVS, ROOM, SIZE, require, sha
import gateway_diagnostic as diag
import generation_recovery as rec
import h53_recovery
import prepare_initial as initial
import room_monitor as monitor
from section1_fixture import EnrollmentFixture
from section1_reservation import enrolled_pair, verify_rom

STEPS = ("gateway", "fixture", "transfer", "verify", "producer", "first-local")
COMMANDS = ("check", "backup-esp2", "backup-gateway", "verify-copies", "build", "review", *STEPS)
VIEW = monitor.ENGINE/"generated/section1-web"


def confirm(phrase):
    require(sys.stdin.isatty() and sys.stdout.isatty())
    require(input(f"Type {phrase} or Ctrl+C to stop: ") == phrase)


def identity(rom):
    return bytes(rom.read_mac()).hex(":")


def station_tag(mac):
    return sha(bytes.fromhex(mac.replace(":", "")))[:16]


def match(rom, offset, data):
    # ROM comparison only. Release approval uses the SHA-256 of each local image.
    require(rom.flash_md5sum(offset, len(data)).lower() == hashlib.md5(data).hexdigest())


def dump(rom, adapter, station, *, progress=None):
    data = bytearray()
    start = time.monotonic()
    rom._port.deadline = start+3600
    step = "adapter"
    try:
        for offset in range(0, SIZE, 65536):
            step = "adapter"
            require(diag.adapter() == adapter)
            step = "ROM read"
            chunk = rom.read_flash(offset, 65536)
            step = "block length"
            require(len(chunk) == 65536)
            step = "ROM digest"
            match(rom, offset, chunk)
            data.extend(chunk)
            count = len(data)//65536
            if progress is not None and (count == 1 or count % 4 == 0):
                print(f"Verified {count}/{SIZE//65536} blocks ({time.monotonic()-start:.0f}s).",
                      file=progress, flush=True)
        step = "final identity"
        require(identity(rom) == station and diag.adapter() == adapter)
    except (KeyboardInterrupt, Exception) as exc:
        # Never print exception text, frame bytes, identifiers or key material.
        reason = ("interrupted" if isinstance(exc, KeyboardInterrupt) else
                  "ROM deadline" if time.monotonic() >= rom._port.deadline else
                  "serial timeout" if isinstance(exc, TimeoutError) or type(exc).__name__ == "SerialTimeoutException" else
                  "I/O failure" if isinstance(exc, OSError) else
                  "ROM response failure" if type(exc).__name__ == "FatalError" else "check failed")
        if progress is not None:
            print(f"Backup stopped at {step} after {len(data)//65536} verified blocks "
                  f"({time.monotonic()-start:.0f}s, {reason}).", file=progress, flush=True)
        raise
    return bytes(data)


def expected(data, image):
    # Retain every byte except sectors intersecting the app image.
    require(0 < len(image) <= END-APP)
    size = (len(image)+4095)//4096*4096
    return data[:APP]+image.ljust(size, b"\xff")+data[APP+size:]


def program(rom, adapter, station, before, name, image):
    """ROM only. No merged binary, stub, mass erase, finish/reset or fallback."""
    release.validate_image(name, image)
    require(not rom.IS_STUB and not rom.sync_stub_detected and identity(rom) == station)
    require(len(before) == SIZE and release.layout(before) == rec.LAYOUT)
    require(rom.FLASH_WRITE_SIZE == 1024 and rom.FLASH_SECTOR_SIZE == 4096)
    after = expected(before, image)
    size = (len(image)+4095)//4096*4096
    require(rom.get_erase_size(APP, size) == size and APP+size <= END)
    require(diag.adapter() == adapter and not rom._port.in_waiting)
    match(rom, 0, before)
    require(identity(rom) == station and diag.adapter() == adapter)
    blocks = rom.flash_begin(size, APP, logging=False)
    require(blocks == size//1024)
    for n in range(blocks):
        start = APP+n*1024
        rom.flash_block(after[start:start+1024], n)
    require(identity(rom) == station and diag.adapter() == adapter)
    match(rom, APP, image)
    match(rom, 0, after)
    require(identity(rom) == station)


def enroll(rom, adapter, folder, station):
    port = rom._port
    require(identity(rom) == station and diag.adapter() == adapter)
    require(not port.dtr and not port.rts and not port.in_waiting)
    port.timeout = .1
    port.write_timeout = .25
    fixture = EnrollmentFixture(port)
    # The same physical handle spans ROM verification and the single manual boot.
    print("NOW tap EN once with BOOT released. Do not reconnect.", file=sys.__stdout__, flush=True)
    class Guarded:
        def readline(self):
            return fixture.readline()

        def write(self, packet):
            require(diag.adapter() == adapter and rom._port is port and port.is_open)
            require(not port.dtr and not port.rts)
            return fixture.write(packet)

    require(initial.transfer_once(Guarded(), **release.inputs(folder), pin_dir=folder/"pin",
                                  authorize_initial=True, authorize_operational=True))
    require(not port.in_waiting and diag.adapter() == adapter)


def enrolled(rom, before, key):
    data = rom.read_flash(NVS.start, NVS.stop-NVS.start)
    require(len(data) == NVS.stop-NVS.start)
    match(rom, NVS.start, data)
    require(enrolled_pair(data, key) == (0, rec.MAX))
    return before[:NVS.start]+data+before[NVS.stop:]


class Run:
    def __init__(self, root):
        self.root = root
        self.work = rec.regular(root.parent/"H53I-ESP2")
        self.folder = rec.regular(self.work/"candidate")
        self.local, self.keys = rec.registration(root)
        self.old = rec.snapshot(root, self.local, self.keys)
        require(self.old.minimum() == 74 and not self.old.transfers and not self.old.local.incident
                and not self.old.wireless.incident)
        self.gateway, self.gateway_image, _ = rec.gateway_inputs(root)
        self.prior = rec.station(root)

    def unchanged(self):
        require(rec.snapshot(self.root, self.local, self.keys) == self.old)

    def check(self):
        draft = h53_recovery._candidate(self.root, self.keys, self.old)
        self.retired = (draft.key, self.keys[ROOM])
        require(not os.getenv("FIREGUARD_VIEWER_JSON") and (VIEW/"index.html").is_file())
        diag.loader(self.root.parent)  # Imports the pinned tool, no discovery or open.
        self.unchanged()

    def validate(self, board, mac, data):
        if board == "ESP-M":
            require(mac == self.gateway and data[APP:APP+len(self.gateway_image)] == self.gateway_image)
        else:
            require(board == "ESP2" and mac not in (self.prior, self.gateway))
        release.eligible(board, data)

    @contextmanager
    def connect(self, board, phase, mac=None):
        adapter = diag.adapter()
        tool, base = diag.loader(self.root.parent)
        print(f"Only {board}, off-board in ROM, isolated USB only. All other boards and supplies OFF.")
        confirm(f"H53I {phase} {board} {adapter[0]}")
        confirm("ONE MANUAL ROM ENTRY")
        self.unchanged()
        with diag.synchronized_connection(adapter, base) as rom:
            observed = identity(rom)
            require(not rom.IS_STUB and not rom.sync_stub_detected)
            if mac is None:
                require(board == "ESP2" and phase == "backup-esp2" and observed not in (self.prior,self.gateway))
                release.fg._mac(observed)
            else:
                require(observed == mac)
            verify_rom(rom, observed, tool)
            require(diag.adapter() == adapter)
            rom._port.deadline = time.monotonic()+300
            yield rom, adapter, observed

    def capture(self, phase):
        board = "ESP2" if phase == "backup-esp2" else "ESP-M"
        require(not (self.work/(board+".dpapi")).exists() and not self.folder.exists())
        self.work.mkdir(mode=0o700, exist_ok=True)
        # Only fixed status labels and block counts. Never tee terminal or UART data.
        console = sys.stdout
        status = self.work / (phase+"-"+secrets.token_hex(8)+".status")
        with status.open("x", encoding="ascii") as log:
            class Progress:
                def write(self, text):
                    log.write(text)
                    console.write(text)

                def flush(self):
                    log.flush()
                    console.flush()

            progress = Progress()
            try:
                print("Waiting for supervised ROM inspection.", file=progress, flush=True)
                with self.connect(board, phase, self.gateway if board == "ESP-M" else None) as (rom, adapter, mac):
                    print("ROM identity checked. Starting read-only backup.", file=progress, flush=True)
                    data = dump(rom, adapter, mac, progress=progress)
                print("ROM read complete. Checking encrypted backup.", file=progress, flush=True)
            except (KeyboardInterrupt, Exception) as exc:
                if isinstance(exc, diag.InspectionHold):
                    # InspectionHold carries the static labels from the diagnostic only.
                    label = str(exc)
                elif isinstance(exc, KeyboardInterrupt):
                    label = "Manual interruption."
                else:
                    label = "Backup guard stopped."
                print(label, file=progress, flush=True)
                raise
        self.unchanged()
        release.save_backup(self.work, board, mac, data)
        require(release.backup(self.work, board) == (mac, data))
        print(board, "encrypted 4 MiB backup verified. No write authorized.", flush=True)
        print("Station fingerprint", station_tag(mac), flush=True)
        if release.layout(data) != rec.LAYOUT:
            print("Unapproved bootloader, partition table or boot selection. App-only path blocked.")
        elif data[END:END+32] != b"\xff"*32:
            print("Secondary slot occupied. App-only path blocked.")
        elif board == "ESP2" and b"fireguard3" in data[NVS]:
            print("Prior enrollment evidence. Initial enrollment blocked.")
        self.validate(board, mac, data)
        print("Layout and eligibility checks passed. Independent custody review required.")

    def originals(self):
        self.saved = {b:release.backup(self.work, b) for b in BOARD}
        for board, (mac, data) in self.saved.items():
            self.validate(board, mac, data)
        self.station = self.saved["ESP2"][0]
        self.base = dict(backups={b:sha((self.work/(b+".dpapi")).read_bytes()) for b in BOARD},
                         previous=self.old.chain, local=self.old.local.digest, wireless=self.old.wireless.digest)

    def copies(self, directory):
        other = directory.resolve(strict=True)
        require(other.drive and other.drive.lower() != self.work.resolve().drive.lower())
        for board in BOARD:
            require(release.backup(other, board) == self.saved[board])
            require(sha((other/(board+".dpapi")).read_bytes()) == self.base["backups"][board])
        confirm("INDEPENDENT BACKUPS VERIFIED")
        release.protect(self.work/"copies.dpapi", self.base)

    def build(self):
        require(not self.folder.exists())
        require(getpass("Witnessed ESP2 station fingerprint from the backup record: ") == station_tag(self.station))
        confirm("APPROVE FACTORY NEW ESP2 FLOOR 0")
        confirm("APPROVE NEW PRIVATE LOCAL CANDIDATE")
        plan = release.plan_for(self.local, self.station, self.gateway)
        key = secrets.token_bytes(32)
        require(key not in self.retired)
        release.stage(self.folder, plan, key)
        hashes = release.compile_apps(self.folder)
        self.unchanged()
        release.protect(self.work/"review.dpapi", self.manifest(hashes))

    def manifest(self, hashes):
        self.binding, self.key = release.profile(self.folder, self.local, self.station, self.gateway, self.retired)
        return dict(**self.base, images=hashes, binding=self.binding.public(), key=sha(self.key),
                    floor=0, scope="new ESP2 USB only")

    def review(self):
        self.apps = release.images(self.folder)
        hashes = {name:sha(data) for name,data in self.apps.items()}
        manifest = self.manifest(hashes)
        require(rec.protected(self.work/"review.dpapi") == manifest)
        self.seal = sha(encode(manifest).encode())
        for name, digest in hashes.items():
            print(name, len(self.apps[name]), digest)
        print("Review SHA-256", self.seal)

    def marker(self, phase, kind):
        return rec.regular(self.work/(phase+"-"+kind+".dpapi"))

    def completed(self, phase):
        item = rec.protected(self.marker(phase,"done"))
        require(item["step"] == phase and item["seal"] == self.seal)
        require(rec.protected(self.marker(phase,"attempt")) == dict(step=phase,seal=self.seal))
        return item

    def mark(self, phase, kind, **fields):
        self.unchanged()
        release.protect(self.marker(phase,kind), dict(step=phase,seal=self.seal,**fields))

    def execute(self, phase):
        for prior in STEPS[:STEPS.index(phase)]:
            self.completed(prior)
        for later in STEPS[STEPS.index(phase):]:
            require(not any(self.marker(later,k).exists() for k in ("attempt","done")))
        board = "ESP-M" if phase == "gateway" else "ESP2"
        station, original = self.saved[board]
        require(getpass("Independently approved review SHA-256: ") == self.seal)
        action = {"gateway":"INSTALL USB ONLY MainUnit","fixture":"INSTALL InitialEnroll",
                  "transfer":"ONE MANUAL APP BOOT AND INITIAL KEY WRITE","verify":"READBACK ONLY",
                  "producer":"INSTALL Room1","first-local":"INSPECT FOR FIRST LOCAL BOOT"}
        confirm(action[phase])
        if phase == "first-local":
            password = getpass("Private local viewer passphrase (16-128 printable ASCII): ")
            require(16 <= len(password) <= 128 and password.isascii() and password.isprintable()
                    and password.strip() == password)
            require(not list(self.work.glob("section1-fg3.*")))
        details = {}
        with self.connect(board, phase, station) as (rom, adapter, mac):
            before = original
            if phase not in ("gateway","fixture"):
                before = expected(original, self.apps["InitialEnroll"])
            if phase in ("verify","producer","first-local"):
                before = enrolled(rom, before, self.key)
                details["nvs"] = sha(before[NVS])
                if phase != "verify":
                    require(details["nvs"] == self.completed("verify")["nvs"])
            if phase == "first-local":
                before = expected(before, self.apps["Room1"])
            match(rom, 0, before)
            require(identity(rom) == station and diag.adapter() == adapter)
            if phase == "first-local":
                start = time.monotonic()
                phrase = f"APPROVE ESP2 {ROOM} 1 {self.binding.acquisition_id}"
                print("New acquisition verified at floor 0.", file=sys.__stdout__, flush=True)
                print("Type "+phrase, file=sys.__stdout__, flush=True)
                require(input() == phrase and time.monotonic()-start <= 120)
                require(enrolled(rom, before, self.key) == before)
                match(rom, 0, before)
                require(identity(rom) == station and diag.adapter() == adapter and time.monotonic()-start <= 180)
            self.mark(phase, "attempt")
            if phase in ("gateway","fixture","producer"):
                name = {"gateway":"MainUnit","fixture":"InitialEnroll","producer":"Room1"}[phase]
                program(rom, adapter, station, before, name, self.apps[name])
                if phase == "gateway":
                    details["adapter"] = list(adapter)
            elif phase == "transfer":
                enroll(rom, adapter, self.folder, station)
            elif phase == "first-local":
                deadline = time.monotonic()+300
        if phase == "first-local":
            self.receive(deadline, password)
        self.mark(phase,"done",**details)
        print(phase, "verified." if phase != "transfer" else "acknowledged. ROM readback required.")

    def receive(self, deadline, password):
        print("Disconnect ESP2 USB. Reassemble unpowered. Connect only isolated ESP-M on its verified USB port.")
        confirm("GATEWAY ONLY ESP2 OFF")
        adapter = tuple(self.completed("gateway")["adapter"])
        require(diag.adapter() == adapter and time.monotonic() < deadline)
        self.unchanged()
        receive(self.work, self.binding, self.key, self.old, password, deadline, adapter)


def receive(work, binding, key, old, password, deadline, adapter):
    db = work/"section1-fg3.sqlite"
    require(not list(work.glob("section1-fg3.*")) and not binding.destination and not binding.relay)
    origin = time.time()
    with db.with_suffix(".origin").open("x", encoding="ascii") as f:
        f.write(str(origin))
        f.flush()
        os.fsync(f.fileno())
    cfg = Config(binding=binding, database=db, continuity=True, telemetry_every=1, retries=0, timeout=.25)
    with LocalViewerRuntime(cfg, {ROOM:key}) as rt:
        require(rt.store.session == 1 and not rt.gate.heads and not rt.store.unresolved(ROOM))
        require(not rt.publisher and not rt.delivery)
        rt.gateway_link = "Waiting for MainUnit"
        with dashboard(rt, VIEW, password) as (port, update), closing(
                monitor.inputs(rt, time.time()-origin, adapter[0])) as stream:
            print(f"http://127.0.0.1:{port}/?mode=local", flush=True)
            def guarded():
                ready = False
                while True:
                    try:
                        item = next(stream)
                    except StopIteration:
                        return
                    except KeyboardInterrupt:
                        # Only finish between commits. Never turn an interrupted
                        # store write, pending challenge or lost link into success.
                        require(ready and not rt.gate.pending and rt.coverage[ROOM] == "verified")
                        return
                    require(not item.event or item.event.kind != Kind.DISCONNECT)
                    if not ready and rt.gateway_link == "MainUnit connected":
                        require(not item.raw and diag.adapter() == adapter and time.monotonic() < deadline)
                        print("MainUnit connected. Power ESP2 once now. Expected generation 1.", flush=True)
                        ready = True
                    yield item
                    pending = rt.gate.pending.get(ROOM)
                    require(not pending or pending.sample.cursor.boot != old.local.head.boot)
            monitor.consume(rt, guarded(), 1, update, peer=old.wireless.head, approval_until=deadline)
            require(rt.counts["fg3_verified"] and not rt.gate.pending and rt.gate.heads[ROOM].generation == 1)


def run(root, phase, extra):
    with rec.owner(root):
        job = Run(root)
        try:
            job.check()
            if phase == "check":
                print("Offline preflight passed. ESP1 held. No device accessed.")
                return
            if phase.startswith("backup-"):
                return job.capture(phase)
            job.originals()
            if phase == "verify-copies":
                return job.copies(Path(extra[0]))
            require(rec.protected(job.work/"copies.dpapi") == job.base)
            if phase == "build":
                job.build()
            job.review()
            if phase in STEPS:
                job.execute(phase)
        finally:
            job.unchanged()
            print("Protected predecessor checkpoints unchanged.")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS or len(sys.argv) != 2+(sys.argv[1]=="verify-copies"):
        sys.exit("Use exactly one H5.3-I phase. See H5.3-I_ESP2.md.")
    try:
        run(Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/C3D-ESP1", sys.argv[1], sys.argv[2:])
    except (KeyboardInterrupt, Exception):
        sys.exit("HOLD. Preserve backups, markers and checkpoints. No automatic retry or rollback.")
