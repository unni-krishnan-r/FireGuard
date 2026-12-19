"""Read-only verification of the recorded package. No network, device, SDK or database."""
from hashlib import sha256
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
DOCS=set(("HANDOVER IMPLEMENTATION_AUDIT RECONCILIATION SECURITY_VALIDATION "
          "LONG_DURATION_VALIDATION FIREBASE_PREFLIGHT LIVE_COMMISSIONING_PLAN "
          "HARDWARE_ACCEPTANCE ACCEPTANCE RISK_REGISTER REGRESSION INVENTORY README").split())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def mapping(name):
    rows=(HERE/name).read_text(encoding="utf8").splitlines()
    entries={}
    for row in rows:
        key,path=row.split("  ",1)
        p=(ROOT/path).resolve()
        assert p.is_relative_to(ROOT) and p not in entries and re.fullmatch("[a-f0-9]{64}",key),path
        entries[p]=key
    return entries


def main():
    if not __debug__:
        raise SystemExit("Enable assertions")
    pins=mapping("release.sha256")
    for p,key in pins.items():
        assert digest(p)==key,p.name
    files={p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert files-{HERE/"release.sha256"}=={p for p in pins if p.is_relative_to(HERE)}
    assert len(pins.keys()-files)==14
    original=mapping("entry.sha256")
    inputs=[p for p in original if "validation" in p.parts or p.name=="day4-advanced-validation.md"]
    assert len(inputs)==96 and all(digest(p)==original[p] for p in inputs)
    assert all(digest(p)==key or p in pins for p,key in original.items())
    assert digest(ROOT/"detection-engine/generated/lab/fit/forest.model.json")==(
        "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c")
    assert DOCS=={p.stem for p in HERE.glob("*.md")}
    links=svg=0
    data={}
    for p in files:
        if p.suffix==".md":
            doc=p.read_text(encoding="utf8")
            for path in re.findall(r"\]\(([^)]+)\)",doc):
                if path.startswith("https://"):
                    continue
                local=(HERE/path).resolve()
                assert local.is_relative_to(ROOT) and local.exists(),(p.name,path)
                links+=1
        if p.suffix==".py":
            compile(p.read_bytes(),str(p),"exec")
        if p.suffix==".svg":
            root=ET.parse(p).getroot()
            assert root.tag.endswith("}svg") and not any(e.tag.endswith("}script") for e in root.iter())
            svg+=1
        if p.suffix==".json":
            data[p.relative_to(HERE/"results").as_posix()]=json.loads(p.read_bytes())
    assert len(data)==20 and svg==4
    for stage,expected in (("baseline",496),("final",525)):
        suite={k:v for f in ("python","continuity","web") for k,v in data[f"{stage}/{f}.json"].items()}
        assert all(v["exit"]==0 for v in suite.values())
        assert all(suite[k]["ports_released"] for k in ("dashboard","operational-rules"))
        total=sum(int(re.search("[0-9]+",text).group()) for row in suite.values()
                  for text in row["counts"] if "pass" in text)
        assert total==expected
    assert data["classify.json"]["counts"]["bodies"]==data["history/replay.json"]["counts"]["unresolved_after_reopen"]==250
    assert data["duration.json"]["hours"]["168"]["counts"]["verified"]==907200
    assert data["boundary.json"]["strict_receipt_freshness"]=="FAIL"
    assert data["security.json"]["packets"]["old_at_receipt_hidden_change"]==1427
    assert data["preflight.json"]["live"] is False
    for name in ("Room1","MainUnit"):
        compiled=data["firmware.json"][name]
        assert compiled["exit"]==0 and compiled["source_and_copy_sha256"]==digest(ROOT/f"firmware/{name}/{name}.ino")
    print(dict(sha256=len(pins),package_files=len(files),historical=len(inputs),documents=len(DOCS),
               local_links=links,svg=svg,json=len(data),baseline=496,final=525,strict_freshness="FAIL"))


if __name__=="__main__":
    main()
