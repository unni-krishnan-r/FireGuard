"""Offline ESP1 preparation. The CLI never opens a device or sends a key."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import sys

from detection_engine.binding import Binding
from detection_engine.proof import Gate, load_keys
import prepare_fg3 as config


def _number(text):
    if not re.fullmatch(r"0|[1-9][0-9]{0,19}", text):
        raise ValueError
    return int(text)


def _array(data):
    return "{" + ", ".join(f"0x{x:02X}" for x in data) + "}"


def _pin(plan, bundle, approved, floor):
    # Recheck the independent plan against every C3-A output before releasing
    # a device-specific build pin. Nothing in the bundle authorizes a reset.
    config._fields(plan, "binding", "gateway", "stations")
    config._input(bundle / "READY")
    binding = Binding.parse(config._input(bundle / "binding.json").read_text(encoding="utf-8"))
    if (binding.public() != plan["binding"] or binding.destination is not None
            or len(binding.nodes) != 1 or binding.gateway == binding.nodes[0][1]
            or binding.environment == "synthetic" and binding.gateway != "demo"):
        raise ValueError
    for name, expected in config._headers(plan, binding).items():
        if config._input(bundle / name).read_text(encoding="utf-8") != expected:
            raise ValueError
    encrypted = approved.suffix == ".dpapi"
    staged = config._input(bundle / ("enrollment.json.dpapi" if encrypted else "enrollment.json"))
    if staged.samefile(approved):
        raise ValueError
    if encrypted:
        from section1_capture import _Protected
        if (bundle / "enrollment.json").exists():
            raise ValueError
        staged, approved = _Protected(staged), _Protected(approved)
    keys = load_keys(staged, binding)
    Gate(keys)
    room = binding.rooms[0]
    if not hmac.compare_digest(keys[room], load_keys(approved, binding)[room]):
        raise ValueError
    station = config._mac(plan["stations"][0]["mac"])
    gateway = config._mac(plan["gateway"]["mac"])
    digest = hashlib.sha256(keys[room]).digest()
    header = (
        "#pragma once\nstatic constexpr fg3::Pin enrollmentPin = {\n"
        f"    {_array(station)},\n"
        f"    {config._entry(gateway, room)},\n"
        f"    {{{floor}ULL, ~{floor}ULL}},\n"
        f"    {_array(digest)}\n"
        "};\n"
    )
    return binding.environment, header, keys[room]


def _verified(plan, bundle, enrollment, trusted_minimum, approved_floor):
    floor = _number(approved_floor)
    if not _number(trusted_minimum) <= floor < 2**64 - 1:
        raise ValueError
    manifest = json.loads(config._input(plan).read_text(encoding="utf-8"),
                          object_pairs_hook=config._unique)
    return _pin(manifest, bundle, config._input(enrollment), floor)


def transfer_once(fixture, *, plan, bundle, enrollment, trusted_minimum, approved_floor,
                  pin_dir, authorize_initial=False, authorize_operational=False):
    """One attempt on an independently secured, identified fixture with bounded I/O.

    The caller owns isolation and timeouts. False requires reconciliation, never retry.
    No CLI transport, serial discovery, reset or raw packet file.
    """
    if authorize_initial is not True:
        return False
    packet = bytearray(b"FG3I")
    try:
        environment, header, key = _verified(plan, bundle, enrollment, trusted_minimum, approved_floor)
        if environment == "operational" and authorize_operational is not True:
            return False
        config._input(pin_dir / "READY")
        if config._input(pin_dir / "EnrollmentPin.h").read_text(encoding="utf-8") != header:
            return False
        if fixture.readline() != b"FG3 WAIT\r\n":
            return False
        packet.extend(key)
        return fixture.write(packet) == len(packet) and fixture.readline() == b"FG3 STORED\r\n"
    except Exception:
        # Even a transport exception may contain the payload. Never forward it.
        return False
    finally:
        packet[:] = bytes(len(packet))


def main(argv=None):
    parser = config._Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--enrollment", type=Path, required=True,
                        help="independent approved input to C3-A")
    parser.add_argument("--trusted-minimum", required=True, help="independently reconciled lower bound")
    parser.add_argument("--approved-floor", required=True, help="explicit uint64 initial value")
    parser.add_argument("--output", type=Path, help="new private build input directory")
    parser.add_argument("--authorize-initial", action="store_true", help="authorize pin creation")
    parser.add_argument("--authorize-operational", action="store_true")
    args = parser.parse_args(argv)
    try:
        environment, header, _ = _verified(args.plan, args.bundle, args.enrollment,
                                           args.trusted_minimum, args.approved_floor)
        if args.output is not None:
            if not args.authorize_initial or (
                    environment == "operational" and not args.authorize_operational):
                raise ValueError
            config._stage(args.output, {"EnrollmentPin.h": header})
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError, OverflowError):
        print("FG3 initial preparation refused. Check approval, floor and private bundle.", file=sys.stderr)
        return 1
    print("FG3 private pin staged." if args.output else "FG3 initial dry run passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
