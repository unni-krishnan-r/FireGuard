"""Offline only. Generate inventory-pinned rules outside the web root for administrator review."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil

from detection_engine.building_bridge import require, routes
from detection_engine.delivery import encode, fingerprint

ROOT=Path(__file__).resolve().parents[2]


def render(inventory, witnessed=False):
    bindings=list(routes(inventory).values())
    require(len(bindings)<=30 and len({b.relay for b in bindings})==1)
    streams=[]
    pairs=[]
    for b in bindings:
        stream=fingerprint(encode([b.source.name,False]))[:16]
        streams.append(f"(stream == '{stream}' && sid == '{b.demo_id}')")
        pairs.append(f"($acquisition == '{b.acquisition_id}' && $room == '{b.rooms[0]}')")
    sites=sorted({b.site for b in bindings})
    firestore=(ROOT/"firestore.operational.rules").read_text()
    if {b.destination.split("/")[0] for b in bindings} == {"fireguard-2027"}:
        marker="    // Default denial"
        require(firestore.count(marker)==1)
        firestore=firestore.replace(marker,(ROOT/"firestore.onboarding.rules").read_text()+"\n"+marker)
    for function,expression in (("member","("+" || ".join(streams)+")"),("assigned","site in "+encode(sites))):
        marker="function "+function+"() {\n        return "
        require(firestore.count(marker)==1)
        firestore=firestore.replace(marker,marker+expression+"\n          && ")
    rules=json.loads((ROOT/("database.fg4.rules.json" if witnessed else "database.fg3.rules.json")).read_bytes())
    for lane in rules["rules"].values():
        for slot in lane["$acquisition"]["$room"].values():
            for direction in (".read",".write"):
                slot[direction]="("+" || ".join(pairs)+") && "+slot[direction]
    return firestore,rules


def main():
    parser=ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--witnessed",action="store_true")
    args=parser.parse_args()
    root=args.directory.resolve(strict=True)
    inventory=(root/"inventory.json").read_text(encoding="utf-8-sig")
    firestore,rules=render(inventory,args.witnessed)
    directory=root/("review-fg4" if args.witnessed else "review-fg3")
    require(not directory.is_relative_to(ROOT/"detection-engine/generated/hosted"))
    directory.mkdir(exist_ok=False)
    (directory/"firestore.rules").write_text(firestore)
    (directory/"database.rules.json").write_text(json.dumps(rules,indent=2))
    shutil.copyfile(ROOT/"firestore.indexes.json",directory/"firestore.indexes.json")
    config={"firestore":{"rules":"firestore.rules","indexes":"firestore.indexes.json"},
            "database":{"rules":"database.rules.json"}}
    (directory/"firebase.json").write_text(json.dumps(config,indent=2))
    print("Review against approved active policies before any deployment",directory)


if __name__=="__main__":
    main()
