"""Validate an offline FG3 plan and optionally stage a new private bundle.

See docs/prepare_fg3.md. No key generation, device access or generation state.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from detection_engine.binding import Binding
from detection_engine.proof import Gate, load_keys


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unrecognized arguments and invalid values.
        super().error("invalid arguments. Use --help and supply file paths only")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _fields(obj, *names):
    if type(obj) is not dict or set(obj) != set(names):
        raise ValueError


def _mac(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value):
        raise ValueError
    address = bytes.fromhex(value.replace(":", ""))
    # FireGuardCommon.h validAddress
    if not any(address) or address[0] & 1:
        raise ValueError
    return address


def _entry(address, room):
    octets = ", ".join(f"0x{octet:02X}" for octet in address)
    return '{{' + octets + '}, "' + room + '"}'


def _headers(plan, binding):
    gateway = plan["gateway"]
    _fields(gateway, "mac", "registry")
    destination = _mac(gateway["mac"])
    registry = gateway["registry"]
    _fields(registry, *binding.rooms)
    stations = plan["stations"]
    if type(stations) is not list or len(stations) != len(binding.nodes):
        raise ValueError

    aliases = dict(binding.nodes)
    seen = {destination}
    entries = []
    headers = {}
    # The station list fixes physical slots independently of host sort order.
    for slot, station in enumerate(stations, 1):
        _fields(station, "room", "alias", "mac", "gateway_mac")
        room = station["room"]
        address = _mac(station["mac"])
        if (aliases.pop(room) != station["alias"] or address in seen
                or address != _mac(registry[room])
                or _mac(station["gateway_mac"]) != destination):
            raise ValueError
        seen.add(address)
        entries.append("    " + _entry(address, room))
        headers[f"firmware/Room{slot}/LocalConfig.h"] = (
            "#pragma once\nstatic constexpr Binding gatewayPeer = "
            + _entry(destination, room) + ";\n"
        )
    headers["firmware/MainUnit/LocalConfig.h"] = (
        "#pragma once\nstatic constexpr Binding registry[] = {\n"
        + ",\n".join(entries) + "\n};\n"
    )
    return headers


def _outside_git(directory):
    # Resolve junctions and symlinks before checking worktrees and submodules.
    directory = directory.resolve(strict=True)
    if not directory.is_dir() or any(
        p.name.lower() == ".git" or (p / ".git").exists()
        for p in (directory, *directory.parents)
    ):
        raise ValueError
    return directory


def _input(path):
    path = path.resolve(strict=True)
    _outside_git(path.parent)
    if not path.is_file():
        raise ValueError
    return path


def _stage(output, files):
    # Never merge, replace or retry inside an existing directory. Python 3.13
    # also honors 0700 at directory creation on Windows.
    root = _outside_git(output.parent) / output.name
    root.mkdir(mode=0o700)
    for name, content in files.items():
        target = root / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(target, "x", encoding="utf-8", newline="\n",
                  opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            stream.write(content)
    # Interrupted bundles are never eligible for use.
    (root / "READY").touch(exist_ok=False)


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--plan", type=Path, required=True, help="private registration plan JSON")
    parser.add_argument("--enrollment", type=Path, required=True, help="private FG3 enrollment JSON")
    parser.add_argument("--output", type=Path, help="new bundle directory outside Git")
    parser.add_argument("--write", action="store_true", help="create the bundle (default is dry run)")
    parser.add_argument("--authorize-operational", action="store_true",
                        help="confirm separate approval for an operational write")
    args = parser.parse_args(argv)
    if args.write and args.output is None:
        parser.error("missing output")

    stage = "private input paths"
    try:
        plan_path = _input(args.plan)
        enrollment_path = _input(args.enrollment)
        stage = "registration plan or host binding"
        plan = json.loads(plan_path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
        _fields(plan, "binding", "gateway", "stations")
        binding = Binding.parse(json.dumps(plan["binding"]))
        if (binding.destination is not None or binding.gateway in dict(binding.nodes).values()
                or binding.environment == "synthetic" and binding.gateway != "demo"):
            raise ValueError

        stage = "station addresses or reciprocal registration"
        files = _headers(plan, binding)
        stage = "authentication enrollment"
        keys = load_keys(enrollment_path, binding)
        Gate(keys)  # Also enforces nonzero and unique per-node credentials.
        # Serialize only validated fields from the same snapshot. Never copy
        # an unchecked or re-opened private input into the bundle.
        files["binding.json"] = json.dumps(binding.public(), indent=2) + "\n"
        files["enrollment.json"] = json.dumps({
            "acquisition_id": binding.acquisition_id,
            "nodes": {alias: keys[room].hex() for room, alias in binding.nodes},
        }, indent=2) + "\n"
        if args.write:
            stage = "operational write authorization"
            if binding.environment == "operational" and not args.authorize_operational:
                raise ValueError
            stage = "output creation (use a fresh directory outside Git)"
            _stage(args.output, files)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        print(f"FG3 preparation failed at {stage}.", file=sys.stderr)
        return 1

    action = "private bundle staged" if args.write else "dry run, no files written"
    print(f"FG3 {binding.environment}, {len(binding.nodes)} room(s) validated, {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
