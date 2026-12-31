"""H5.3-H offline review. No device discovery, live switch or registration edits."""
from dataclasses import dataclass, replace
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import sys
import zipfile

from detection_engine.binding import Binding
from detection_engine.proof import Gate, load_keys
import generation_recovery as recovery
from prepare_fg3 import _unique
from prepare_initial import _array
from section1_capture import _Protected
from section1_reservation import require

MANIFEST = "501ff29d28065c5414c061620aaf749a7e440d9784d0ce10d49a1d84103e5a2c"
FLOOR = 104  # Equality check for this draft only. Never an independent approval.


@dataclass(frozen=True, repr=False)
class Candidate:
    local: Binding
    key: bytes
    prior_key: bytes
    station: str
    layout: bytes
    transition: bytes
    producer: bytes
    predecessor: recovery.State

    @property
    def room(self):
        room, = self.local.rooms
        return room

    def check(self):
        old = self.predecessor
        pinned = old.pinned
        require(self.local == replace(pinned, destination=None, relay=None,
                                      demo_id=self.local.demo_id, acquisition_id=self.local.acquisition_id))
        require(not {self.local.demo_id, self.local.acquisition_id} & {pinned.demo_id, pinned.acquisition_id})
        require(not old.local.incident and not old.wireless.incident and old.minimum() <= FLOOR)
        require(old.local.head and old.wireless.head and not old.transfers)
        require(not hmac.compare_digest(self.key, self.prior_key))
        Gate({self.room: self.key})


def _read(base, name):
    path = recovery.regular(base)
    for part in Path(name).parts:
        require(part not in (".", "..") and not Path(part).anchor)
        path = recovery.regular(path/part)
    return path.read_bytes()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _package(folder):
    raw = _read(folder, "manifest.json")
    require(_sha(raw) == MANIFEST)
    m = json.loads(raw, object_pairs_hook=_unique)
    require(m["authorization"] is False and m["prior_history"] == "unresolved"
            and m["observed_prior_floor"] == FLOOR)
    files = {}
    for name, digest in m["files"].items():
        data = _read(folder, name)
        require(_sha(data) == digest)
        if not name.endswith(".elf"):
            files[name] = data
    for name, info in m["images"].items():
        image = files[f"build-{name}/{name}.ino.bin"]
        require(0 < len(image) == info["bytes"] <= 0x140000 and _sha(image) == info["sha256"]
                and info["layout"] == recovery.LAYOUT and info["wrap_calls"] == 2)
    return files


def _archive(private, folder):
    with zipfile.ZipFile(io.BytesIO(_Protected(folder/"prior-host-evidence.zip.dpapi").read_bytes())) as archive:
        hashes = json.loads(archive.read("SHA256.json"), object_pairs_hook=_unique)
        require(len(hashes) == 43 and len(archive.namelist()) == 44)
        for name, digest in hashes.items():
            require(_sha(archive.read(name)) == digest == _sha(_read(private, name)))


def _candidate(root, keys, state):
    folder = root.parent/"H53G-offline"
    files = _package(folder)
    _archive(root.parent, folder)
    binding = Binding.parse(files["proposed-binding.json"])
    require(binding.destination == state.pinned.destination == "fireguard-2027/asia-south1"
            and binding.relay == state.pinned.relay and binding.nodes == (("B1-F1-R101", "ESP1"),))
    room, = binding.rooms
    fresh = load_keys(_Protected(folder/"candidate-key.dpapi"), binding)[room]
    _, layout = recovery.release(root)
    recovery.gateway_inputs(root)
    pin = _read(root, "pin/EnrollmentPin.h").decode()
    require(files["RekeyOnce/PriorPin.h"].decode().splitlines() ==
            pin.replace("enrollmentPin", "priorPin").splitlines())
    expected = pin.replace(_array(hashlib.sha256(keys[room]).digest()), _array(hashlib.sha256(fresh).digest()))
    expected = expected.replace("{0ULL, ~0ULL}", "{104ULL, ~104ULL}")
    require(files["Room1/EnrollmentPin.h"] == files["RekeyOnce/EnrollmentPin.h"]
            and files["Room1/EnrollmentPin.h"].decode().splitlines() == expected.splitlines())
    for board in ("Room1", "MainUnit"):
        name = board+"/LocalConfig.h"
        require(files[name].splitlines() == _read(root, "bundle/firmware/"+name).splitlines())
    for name in ("Transition.h", "RekeyOnce.ino"):
        require(files["RekeyOnce/"+name] == _read(Path(__file__).resolve().parents[2]/"firmware/RekeyOnce", name))
    candidate = Candidate(replace(binding, destination=None, relay=None), fresh, keys[room],
                          recovery.station(root), layout, files["build-RekeyOnce/RekeyOnce.ino.bin"],
                          files["build-Room1/Room1.ino.bin"], state)
    candidate.check()
    return candidate


def check(root):
    """Verify the inactive package under the site lock. Do not release a key or profile."""
    with recovery.owner(root):
        local, keys = recovery.registration(root)
        before = recovery.snapshot(root, local, keys)
        try:
            _candidate(root, keys, before)
        finally:
            require(recovery.snapshot(root, local, keys) == before)


def main():
    if sys.argv[1:] != ["--check"]:
        sys.exit("Offline only. Use --check.")
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private/C3D-ESP1"
    try:
        check(root)
    except Exception:
        sys.exit("H5.3-H hold. Check package, archived evidence, pairing and protected checkpoints privately.")
    print("H5.3-G artifacts, backup, candidate key, local binding and unchanged predecessor verified.")
    print("OFFLINE ONLY. Prior history unresolved. No release or boot authorized.")


if __name__ == "__main__":
    main()
