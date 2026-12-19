"""Local, read-only verification. Requires no imports from the application or SDKs."""
from hashlib import sha256
import json
from pathlib import Path
import re
import xml.etree.ElementTree as xml
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
P2=HERE.parent/"restart_phase2"
P3=HERE.parent/"release_phase3"
DOCS=set(("HANDOVER DESIGN IMPLEMENTATION INCIDENT_INTEGRITY REFERENCE_CONTINUITY QUOTA_AND_DELIVERY "
          "SENSOR_RESILIENCE COMPUTATIONAL_VALIDATION SECURITY_VALIDATION LONG_DURATION_VALIDATION "
          "REGRESSION RELEASE_AUDIT ACCEPTANCE RISK_REGISTER FIREBASE_READINESS HARDWARE_ACCEPTANCE "
          "INVENTORY README").split())
MODEL="38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"


def pins(p):
    result={}
    for line in p.read_text(encoding="utf8").splitlines():
        key,rel=line.split("  ",1)
        path=(ROOT/rel).resolve()
        assert re.fullmatch("[a-f0-9]{64}",key) and path.is_relative_to(ROOT)
        assert rel==path.relative_to(ROOT).as_posix() and rel not in result,rel
        result[rel]=key
    return result


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def history():
    early=pins(HERE/"entry.sha256")
    assert len(early)==355
    archives={}
    for z in HERE.glob("entry_*.zip"):
        with ZipFile(z) as archive:
            for entry in archive.infolist():
                name=entry.filename
                assert name in early and name not in archives and entry.file_size<2000000
                archives[name]=sha256(archive.read(entry)).hexdigest()
                assert archives[name]==early[name],name
    changed={k for k,v in early.items() if digest(ROOT/k)!=v}
    assert changed<=archives.keys() and len(changed)==17,changed
    historical={p for p in early if p.startswith("detection-engine/validation/")
                or p=="detection-engine/docs/day4-advanced-validation.md"}
    assert len(historical)==147 and not historical.intersection(changed)
    for file,count in [(P2/"baseline.sha256",45),(P3/"release.sha256",64)]:
        old=pins(file)
        assert len(old)==count
        for name,key in old.items():
            assert early[name]==key,name
    assert digest(ROOT/"detection-engine/generated/lab/fit/forest.model.json")==MODEL
    print("Entry",len(early),"archived",len(archives),"changed",len(changed),
          "preserved historical",len(historical),"Phase 3 pins at entry",64,"model OK")
    return early


def main():
    if not __debug__:
        raise SystemExit("Enable Python assertions")
    package=HERE/"release.sha256"
    release=pins(package)
    for path,key in release.items():
        assert digest(ROOT/path)==key,path
    early=history()
    assert early.keys()<=release.keys()
    files={p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert files-{package}=={ROOT/k for k in release if (ROOT/k).is_relative_to(HERE)}
    assert len(release)-len(files)+1==len(early)+8
    assert DOCS=={p.stem for p in HERE.glob("*.md")}
    links=charts=0
    data={}
    for p in files:
        if p.suffix==".md":
            for target in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf8")):
                if target.startswith("https://"):
                    continue
                path=(p.parent/target).resolve()
                assert path.is_relative_to(ROOT) and path.exists(),(p.name,target)
                links+=1
        elif p.suffix==".svg":
            assert xml.parse(p).getroot().tag=="{http://www.w3.org/2000/svg}svg"
            charts+=1
        elif p.suffix==".json":
            data[p.relative_to(HERE/"results").as_posix()]=json.loads(p.read_text(encoding="utf8"))
    assert charts==3
    for stage,total in (("entry",525),("final",602)):
        modes=[data[f"{stage}/{k}.json"] for k in ("python","continuity","web")]
        assert all(case["exit"]==0 for mode in modes for case in mode.values())
        counts=[n for mode in modes for case in mode.values() for n in case["counts"]]
        assert sum(int(n.split()[0]) if n.endswith(" passed") else
                   int(n.split()[-1]) if n.startswith("# pass ") else 0 for n in counts)==total
        assert all(modes[-1][k]["ports_released"] for k in ("operational-rules","dashboard"))
    assert data["recheck/replay.json"]["counts"]==data["history/replay.json"]["counts"]
    assert data["recheck/references.json"]["totals"]==data["references.json"]["totals"]
    for k in ("profiles","projections"):
        assert data["delivery.json"][k]==data["recheck/delivery.json"][k]
    for name in ("Room1","MainUnit"):
        assert digest(ROOT/"firmware"/name/(name+".ino"))==data["firmware.json"][name]["source_and_copy_sha256"]
    assert data["sensors_classification.json"]["environment"]["model_sha256"]==MODEL
    assert data["incident_states/state.json"]["mismatches"]==0
    assert len(data["recheck/migration_v5/persistence.json"]["cuts"])==9
    assert data["horizon.json"]["dense"]["720"]["evaluations"]==3888000
    print("Verified",len(release),"pins,",len(files),"package files,",len(DOCS),"docs,",
          links,"local links,",len(data),"JSON,",charts,"SVG, regression 525 -> 602")


if __name__=="__main__":
    main()
