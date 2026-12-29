"""Local release-01 receiver. Default operation checks the sealed inputs without opening a port."""
import argparse
from contextlib import closing, nullcontext
from getpass import getpass
import ctypes as c
from datetime import UTC, datetime
from itertools import takewhile
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys

import serial

from detection_engine.binding import Binding
from detection_engine.contract import Kind, Quality
from detection_engine.delivery import encode
from detection_engine.gateway import Capacity, ports
from detection_engine.proof import DEADLINE, Gate, load_keys
from detection_engine.fg3_receipts import LocalViewerRuntime
from detection_engine.local_view import dashboard
from detection_engine.runtime import Config, serial_inputs
import prepare_fg3
import prepare_initial


class _Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


class _Protected:
    """Read a CurrentUser DPAPI document directly into the existing key loader."""
    def __init__(self, path):
        self.path = path

    def read_bytes(self):
        encrypted = c.create_string_buffer(self.path.read_bytes())
        source = _Blob(len(encrypted)-1, c.addressof(encrypted))
        result = _Blob()
        if not c.windll.crypt32.CryptUnprotectData(
                c.byref(source), None, None, None, None, 1, c.byref(result)):
            raise ValueError("protected input unavailable")
        try:
            return c.string_at(result.data, result.size)
        finally:
            c.memset(result.data, 0, result.size)
            c.windll.kernel32.LocalFree(c.c_void_p(result.data))


def registration(root):
    bundle = root / "bundle"
    plan_bytes = (root/"plan.json").read_bytes()
    if hashlib.sha256(plan_bytes).hexdigest() not in (root/"plan.sha256").read_text().lower().split():
        raise ValueError
    plan = json.loads(plan_bytes, object_pairs_hook=prepare_fg3._unique)
    binding = Binding.parse((bundle/"binding.json").read_text(encoding="utf8"))
    if (binding.environment != "operational" or binding.destination or
            binding.nodes != (("B1-F1-R101", "ESP1"),) or binding.public() != plan["binding"] or
            not (bundle/"READY").is_file() or not (root/"pin/READY").is_file() or
            (bundle/"enrollment.json").exists() or (root/"working/approved-enrollment.json").exists()):
        raise ValueError
    for name, expected in prepare_fg3._headers(plan, binding).items():
        if (bundle/name).read_text(encoding="utf8") != expected:
            raise ValueError
    keys = load_keys(_Protected(bundle/"enrollment.json.dpapi"), binding)
    Gate(keys)
    room, = binding.rooms
    master = load_keys(_Protected(root/"ESP1-master.dpapi"), binding)
    if not hmac.compare_digest(master[room], keys[room]):
        raise ValueError
    pin = (root/"pin/EnrollmentPin.h").read_text(encoding="utf8")
    if (prepare_initial._array(hashlib.sha256(keys[room]).digest()) not in pin or
            prepare_initial._array(prepare_fg3._mac(plan["stations"][0]["mac"])) not in pin or
            prepare_fg3._entry(prepare_fg3._mac(plan["gateway"]["mac"]), room) not in pin or
            "{0ULL, ~0ULL}" not in pin or
            any((root/"release-01"/name/"EnrollmentPin.h").read_text(encoding="utf8") != pin
                for name in ("InitialEnroll", "Room1"))):
        raise ValueError
    return binding, keys


def first_generation(root, binding):
    """A controlled pre-capture Room1 boot may have consumed the first reservation."""
    record = root/"working/section1-before-capture.dpapi"
    if record.is_symlink() or record.is_junction():
        raise ValueError("unsafe reservation record")
    if not record.exists():
        return 1
    ledger = json.loads(_Protected(record).read_bytes(), object_pairs_hook=prepare_fg3._unique)
    if (type(ledger) is not dict or set(ledger) != {"binding", "floor", "inverse"}
            or ledger["binding"] != binding.public()
            or type(ledger["floor"]) is not int or not 0 < ledger["floor"] < 2**64-1
            or type(ledger["inverse"]) is not int or ledger["floor"] ^ ledger["inverse"] != 2**64-1):
        raise ValueError("reservation mismatch")
    return ledger["floor"] + 1


def observations(rt, stream, generation, update=None):
    """Only report decisions returned after a completed proof and SQLite commit."""
    room, = rt.cfg.binding.rooms
    previous = rt.gate.heads.get(room)
    consecutive = 0
    for item in stream:
        wait = rt.gate.pending.get(room)
        result = rt.process(item)
        if item.event and item.event.kind == Kind.DISCONNECT:
            raise RuntimeError("serial disconnected")
        if (rt.coverage[room] in ("clock_fault", "untrusted", "storage_fault", "conflict", "legacy_unverified")
                or any(rt.counts[name] for name in ("frame_rejected", "fg3_unmatched_proof",
                                                     "fg3_retired", "fg3_historical", "registration_rejected"))):
            raise RuntimeError("identity or authentication hold")
        if room in rt.gate.pending and rt.gate.pending[room].sample.cursor.generation != generation:
            raise RuntimeError("unexpected generation")
        if update:
            update()
        if not result:
            if rt.coverage[room] not in ("awaiting_proof", "verified"):
                consecutive = 0
            continue
        snap, _ = result
        if not rt.confirmed:
            consecutive = 0
            yield dict(room=room, elapsed_s=item.at, health=snap.health, severity=snap.severity)
            continue
        head = rt.gate.heads[room]
        reading = rt.confirmed.event.reading
        if (not wait or head.generation != generation or not 0 <= item.at-wait.started <= DEADLINE or
                rt.store.unresolved(room) or rt.store.sync_error):
            raise RuntimeError("generation, proof or storage hold")
        if previous and (previous.generation != head.generation or previous.seq+1 != head.seq or
                         "COMMUNICATION_RESTORED" in snap.reasons):
            consecutive = 0
        previous = head
        all_valid = all(m.quality == Quality.VALID for m in reading.measurements)
        consecutive = consecutive+1 if all_valid and reading.uptime_ms >= 600000 else 0
        yield dict(room=room, committed_utc=datetime.now(UTC).isoformat(), elapsed_s=item.at,
                   generation=head.generation, sequence=head.seq, uptime_ms=reading.uptime_ms,
                   proof_ms=round((item.at-wait.started)*1000, 3), severity=snap.severity,
                   health=snap.health, incident=snap.incident_id, faults=rt.health()["freshness"][room]["sensor_faults"],
                   fields={sensor.value: feature.current.value for sensor, feature in snap.features.items()},
                   consecutive_full_samples=consecutive)


def main(*, viewer_password=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verified-gateway-port", help="only after independent ESP-M verification")
    parser.add_argument("--generation", type=int, help="expected reservation from the independent ledger")
    parser.add_argument("--resume-origin", type=float, help="continuing elapsed seconds, including outage")
    parser.add_argument("--dashboard", action="store_true", help="serve the built viewer on loopback during capture")
    parser.add_argument("--build", action="store_true", help="build the local dashboard before opening the receiver")
    parser.add_argument("--finish-on-five", action="store_true",
                        help="stop and reopen SQLite after the first five consecutive full samples")
    args = parser.parse_args()
    if args.build:
        if not args.dashboard or os.getenv("FIREGUARD_VIEWER_JSON"):
            parser.error("use --dashboard in an isolated shell without viewer commissioning settings")
        subprocess.run(["node", "node_modules/vite/bin/vite.js", "build",
                        "--outDir", "detection-engine/generated/section1-web"],
                       cwd=Path(__file__).resolve().parents[2], check=True)
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/C3D-ESP1"
    if any(p.is_symlink() or p.is_junction() for p in (root.parent, root, root/"working", root/"bundle", root/"pin")):
        raise ValueError
    binding, keys = registration(root)
    db = root/"working/section1-fg3.sqlite"
    room, = binding.rooms
    port = args.verified_gateway_port
    if not port:
        print(encode(dict(preflight="passed", room=room, checkpoint_exists=db.exists(), port_opened=False,
                          expected_first_generation=None if db.exists() else first_generation(root, binding))))
        return
    # First-acquisition tooling cannot bypass the paired site's reservation
    # fence or its cross-profile owner lock.
    if ((root.parent/"commission.json").exists() or (db.parent/"commissioned-fg3.sqlite").exists()
            or any(db.parent.glob("local-restart-*"))):
        raise ValueError("paired site requires room_monitor")
    usb = [p["device"] for p in ports() if (p["vid"], p["pid"]) == (0x10c4, 0xea60)]
    resume = args.resume_origin is not None
    origin = args.resume_origin if resume else 0.
    if (usb != [port] or db.is_symlink() or not args.generation or not 1 <= args.generation < 2**64 or
            not 0 <= origin < float("inf") or db.exists() != resume or
            (not resume and (args.generation != first_generation(root, binding) or any(db.parent.glob(db.name+"*"))))):
        raise ValueError
    cfg = Config(database=db, binding=binding, continuity=True, telemetry_every=1,
                 retries=0, timeout=.25)
    if args.dashboard:
        if viewer_password is None and not sys.stdin.isatty():
            raise ValueError("interactive console required")
        directory = Path(__file__).resolve().parents[1]/"generated/section1-web"
        password = (getpass("New local viewer passphrase (16-128 printable ASCII characters): ")
                    if viewer_password is None else viewer_password)
        if (not (directory/"index.html").is_file() or not 16 <= len(password) <= 128
                or not password.isascii() or not password.isprintable() or password.strip() != password):
            raise ValueError("dashboard build or passphrase missing")
    with LocalViewerRuntime(cfg, keys) as rt:
        prior = rt.gate.heads.get(room)
        if (any(s.clock >= origin for s in rt.monitor.rooms.values()) or rt.store.unresolved(room)
                or (not prior and args.generation != first_generation(root, binding))
                or (prior and not prior.generation <= args.generation <= prior.generation+1)):
            raise ValueError
        Capacity(rt, 1, origin, 900, False, None)
        def status(state):
            print(encode(dict(serial=state, environment=binding.environment)), flush=True)

        stream = serial_inputs(cfg, port, binding.source, binding.rooms, opener=serial.Serial,
                               outbound=rt.requests, origin=origin, status=status)
        complete = False
        viewer = dashboard(rt, directory, password) if args.dashboard else nullcontext((None, None))
        with closing(stream), viewer as (http_port, update):
            if http_port:
                print(f"Local viewer http://127.0.0.1:{http_port}/?mode=local", flush=True)
            bounded = takewhile(lambda item: item.at-origin < 900, stream)
            for row in observations(rt, bounded, args.generation, update):
                print(encode(row), flush=True)
                complete |= row.get("consecutive_full_samples", 0) >= 5
                if complete and args.finish_on_five:
                    break
        head = rt.gate.heads.get(room)
        outstanding = rt.health()["outstanding"]
        complete &= rt.counts["fg3_verified"] >= 5
    with LocalViewerRuntime(cfg, keys) as reopened:
        if not head or reopened.gate.heads.get(room) != head or reopened.health()["outstanding"] != outstanding:
            raise RuntimeError
        print(encode(dict(reopen_verified=True, retained=outstanding, last_sequence=head.seq,
                          generation=head.generation, verified_count=rt.counts["fg3_verified"],
                          proof_expired=rt.counts["proof_expired"],
                          last_elapsed_s=reopened.monitor.rooms[binding.source, room].clock,
                          five_full_samples=complete)))
    if not complete:
        raise SystemExit("Incomplete physical sample run. Preserve the database.")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit("HOLD. Check registration, device, generation and checkpoint privately. Do not reset or retry.")
