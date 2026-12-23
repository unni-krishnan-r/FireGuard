"""Offline configuration generator. No SDK, serial, upload or remote calls."""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import sys

from detection_engine.binding import Binding
from detection_engine.delivery import encode, fingerprint
from prepare_fg3 import _headers, _input, _unique

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8443"


def documents(local, settings):
    if set(settings) != {"project", "location", "api_key", "app_id", "relay", "sender", "reporter",
                         "gateway_email", "engine_email", "ledger", "enabled"}:
        raise ValueError
    p, loc = settings["project"], settings["location"]
    if (settings["enabled"] is not True or local.destination or local.relay or
            settings["gateway_email"].casefold() == settings["engine_email"].casefold()
            or not re.fullmatch(r"AIza[\w-]{35}", settings["api_key"])
            or not re.fullmatch(r"1:\d+:web:[a-zA-Z0-9]+", settings["app_id"])):
        raise ValueError
    binding = Binding.parse(encode(dict(local.public(), destination=p+"/"+loc, relay=settings["relay"])))
    if not binding.relay:
        raise ValueError
    room, = binding.rooms
    stream = fingerprint(encode([binding.source.name, False]))[:16]
    session = dict(site=binding.site, session="FireGuard", stream=stream, rooms=[room],
                   binding=binding.public(), fg3=True)
    plan = {k: settings[k] for k in ("project", "location", "sender", "reporter", "ledger", "enabled")}
    plan["binding"] = binding.public()
    claims = {role: dict(fg3_acquisition=binding.acquisition_id, fg3_room=room, fg3_role=role)
              for role in ("gateway", "engine")}
    claims["viewer"] = dict(fireguard_reader=True, fireguard_stream=stream, fireguard_session=binding.demo_id)
    return {"commission.json": plan, "engine.json": dict(email=settings["engine_email"], api_key=settings["api_key"]),
            "viewer.json": dict(enabled=True, origin=ORIGIN, projectId=p, location=loc,
                                apiKey=settings["api_key"], appId=settings["app_id"], session=session),
            "claims.json": claims}


def literal(value):
    if not value or "\0" in value:
        raise ValueError
    return '"' + "".join(f"\\x{x:02x}" for x in value.encode("utf8")) + '"'


def main(argv=None, *, gateway_password=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", action="store_true", help="also stage private MainUnit sources")
    args = parser.parse_args(argv)
    private = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
    root = private/"C3D-ESP1"
    settings = json.loads(_input(private/"wireless.json").read_bytes(), object_pairs_hook=_unique)
    bundle = root/"bundle"
    binding = Binding.parse(_input(bundle/"binding.json").read_text(encoding="utf8"))
    raw = _input(root/"plan.json").read_bytes()
    plan = json.loads(raw, object_pairs_hook=_unique)
    if (fingerprint(raw.decode("utf8")) not in _input(root/"plan.sha256").read_text().lower().split()
            or plan["binding"] != binding.public()):
        raise ValueError
    config = _headers(plan, binding)["firmware/MainUnit/LocalConfig.h"]
    if config != _input(bundle/"firmware/MainUnit/LocalConfig.h").read_text(encoding="utf8"):
        raise ValueError
    docs = documents(binding, settings)
    for name, data in docs.items():
        path = private/name
        if path.exists() and json.loads(_input(path).read_bytes(), object_pairs_hook=_unique) != data:
            raise ValueError
    if args.firmware:
        if not sys.stdin.isatty():
            raise ValueError
        roots = _input(private/"firebase-roots.pem").read_text(encoding="ascii")
        if "PRIVATE KEY" in roots:
            raise ValueError
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=roots)
        values = dict(database=settings["relay"], apiKey=settings["api_key"], email=settings["gateway_email"],
                      acquisition=binding.acquisition_id, room=binding.rooms[0], roots=roots,
                      password=gateway_password or getpass("Dedicated Firebase gateway password: "))
        while True:
            values["ssid"] = getpass("2.4 GHz SSID: ")
            values["wifiPassword"] = getpass("Wi-Fi password: ")
            if (0 < len(values["ssid"].encode()) <= 32 and 8 <= len(values["wifiPassword"].encode()) <= 63
                    and values["wifiPassword"] == getpass("Confirm Wi-Fi password: ")
                    and input(f"Network {values['ssid']!r} correct? Type YES to stage: ").strip().upper() == "YES"):
                break
            print("Check network name and passwords and retry.")
        if len(values["ssid"].encode()) > 32 or not 8 <= len(values["wifiPassword"].encode()) <= 63:
            raise ValueError
        header = "#pragma once\nnamespace cloud {\n" + "".join(
            f"constexpr char {k}[] = {literal(v)};\n" for k, v in values.items()) + "}\n"
        target = private/"MainUnit"
        target.mkdir(mode=0o700, exist_ok=False)
        for name in ("MainUnit.ino", "FirebaseRelay.h"):
            shutil.copyfile(ROOT/"firmware/MainUnit"/name, target/name)
        (target/"LocalConfig.h").write_text(config, encoding="utf8")
        (target/"FirebaseConfig.h").write_text(header, encoding="ascii")
    for name, data in docs.items():
        path = private/name
        if not path.exists():
            with path.open("x", encoding="utf8") as f:
                json.dump(data, f, indent=2)
    print("Private configuration prepared. No deployment or network access.")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit("Preparation stopped. Check private settings, registration, PEM file and existing outputs.")
