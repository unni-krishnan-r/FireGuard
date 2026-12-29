"""Dedicated Windows receiver for separately approved FG4 installations. Never opens a serial port."""
import argparse
import hashlib
from contextlib import closing
from getpass import getpass
import json
import math
import os
from pathlib import Path
import sys
import time

import generation_recovery as recovery
from room_monitor import commissioned
from section1_capture import registration
from section1_reservation import save_record
from detection_engine.binding import _unique
from detection_engine.boot_trial import require
from detection_engine.delivery import encode
from detection_engine.fg3_receipts import CommissionedRuntime
from detection_engine.firebase_relay import WitnessRelay, relay_inputs
from detection_engine.runtime import Config
from detection_engine.witness import Witness, RemoteAnchor


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--enroll",type=Path,help="reviewed private release manifest")
    parser.add_argument("--through",type=int)
    args = parser.parse_args()
    require(sys.stdin.isatty() and bool(args.enroll)==(args.through is not None))
    private = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
    root = private/"C3D-ESP1"
    work = root/"working"
    with recovery.owner(root):
        local,keys = registration(root)
        plan = commissioned(private/"commission.json",local)
        from detection_engine.pilot import preflight
        plan = preflight(plan)
        binding = plan.binding
        require(binding.relay and os.getenv("FIREGUARD_WITNESS")==binding.destination+"/"+binding.demo_id)
        marker = recovery.regular(work/"fg4-release.dpapi")
        ledger = recovery.regular(work/"fg4-witness.sqlite")
        room, = binding.rooms
        if args.enroll:
            before = recovery.snapshot(root,local,keys)
            prior = before.resume(True)
            require(before.transfers and before.pinned==binding and not before.wireless.incident
                    and prior<args.through<=recovery.MAX)
            manifest = json.loads(args.enroll.read_bytes(),object_pairs_hook=_unique)
            require(manifest["fixture"] is False and manifest["binding"]==binding.public())
            images = manifest["images"]
            for name in ("fg4-Room1.bin","fg4-MainUnit.bin"):
                image = recovery.regular(args.enroll.parent/name).read_bytes()
                require(0 < len(image)==images[name]["bytes"] <= 1310720 and image[0]==0xe9
                        and hashlib.sha256(image).hexdigest()==images[name]["sha256"])
            require(input("Exact independently rechecked mounted ROM floor before migration: ")==str(prior))
            release = dict(binding=binding.public(),chain=before.chain,local=before.local.digest,
                           first=prior+1,through=args.through,roomImage=images["fg4-Room1.bin"]["sha256"],
                           gatewayImage=images["fg4-MainUnit.bin"]["sha256"],
                           peer=before.local.head.boot.hex() if before.local.head else None)
            print("Verify independently inspected floor, reviewed images and exclusive receiver",encode(release))
            phrase = f"APPROVE FG4 {room} {prior+1} THROUGH {args.through} {binding.destination}"
            require(input("Type "+phrase+" to enroll: ")==phrase)
            require(recovery.snapshot(root,local,keys)==before)
            save_record(marker,encode(release).encode())
        else:
            release = recovery.protected(marker)
            require(release["binding"]==binding.public() and ledger.is_file())
            require(recovery.checkpoint(work,local,keys).digest==release["local"])
        db = recovery.regular(work/"commissioned-fg3.sqlite")
        require(db.is_file())
        origin = time.time()-float(recovery.regular(db.with_suffix(".origin")).read_bytes())
        require(math.isfinite(origin) and origin>=0)
        prior_state = recovery.checkpoint(work,binding,keys)
        require(prior_state.head)
        settings = json.loads((private/"engine.json").read_bytes(),object_pairs_hook=_unique)
        require(set(settings)=={"api_key","email"})
        if not args.enroll:
            relay = WitnessRelay(binding,**settings,password=getpass("Relay engine password: "))
        cfg = Config(binding=binding,database=db,telemetry_every=1,continuity=True,timeout=.25,retries=0)
        with closing(plan.event_writer()) as sdk, CommissionedRuntime(cfg,keys) as rt:
            rt.store.transport="rtdb"
            rt.store.pilot=True
            require(rt.gate.heads.get(room)==prior_state.head and rt.store.session==prior_state.session+1
                    and not rt.store.unresolved(room))
            witness = Witness(rt,ledger,RemoteAnchor(sdk),release)
            if args.enroll:
                witness.enroll()
            witness.verify()
            if args.enroll:
                print("Enrolled. Receiver stopped. No device command sent.")
                return
            plan.start(rt)
            origin = time.time()-float(db.with_suffix(".origin").read_bytes())
            with closing(relay_inputs(rt,origin,relay,witness=witness)) as stream:
                last = None
                for item in stream:
                    rt.process(item)
                    state = (rt.gateway_link,rt.coverage.get(room),rt.gate.heads[room].generation)
                    if last!=state:
                        print(*state,flush=True)
                        last = state


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("FG4 hold: "+type(exc).__name__) from None
