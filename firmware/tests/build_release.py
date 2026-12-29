"""Offline application binaries only. Never call an uploader or access hardware."""
from argparse import ArgumentParser
from pathlib import Path
import json
import hashlib
import shutil
import tempfile
from offline_trial import OUT, build, prepare

parser = ArgumentParser()
parser.add_argument("--cache",type=Path)
parser.add_argument("--headers",type=Path,help="approved private header tree outside the checkout")
parser.add_argument("--output",type=Path)
args = parser.parse_args()
work = args.cache.resolve() if args.cache else prepare()
if work.parent != OUT or not work.name.startswith("trial-"):
    parser.error("expected an offline trial cache")
if args.headers:
    from detection_engine.binding import Binding
    from detection_engine.delivery import encode
    binding = Binding.parse((args.headers/"binding.json").read_text(encoding="utf-8-sig"))
    if not binding.relay:
        parser.error("private relay binding required")
    context = hashlib.sha256(encode(binding.public()).encode()).digest()[:16]
    if not args.output or any(p.resolve().is_relative_to(OUT.parents[1]) for p in (args.headers,args.output)):
        parser.error("private headers and output must stay outside the checkout")
    # Keep all intermediate files with private headers outside the shared build cache.
    args.output.mkdir(exist_ok=False)
    target = args.output
    cfg = json.loads((work/"offline.yaml").read_bytes())
    cfg["build_cache"]["path"] = str(target.resolve()/"cache")
    cfg["directories"]["user"] = str(target.resolve()/"user")
    (target/"offline.yaml").write_text(json.dumps(cfg))
    shutil.copytree(work/"user",target/"user")
    for name, files in (("Room1",("LocalConfig.h","EnrollmentPin.h")),
                        ("MainUnit",("LocalConfig.h","FirebaseConfig.h"))):
        (target/"headers"/name).mkdir(parents=True)
        for filename in files:
            shutil.copyfile(args.headers/name/filename,target/"headers"/name/filename)
    args.headers = target/"headers"
    (args.headers/"Room1/BootContext.h").write_text(
        "constexpr uint8_t bootContext[16]={"+",".join(map(str,context))+"};\n")
    work = target.resolve()
else:
    target = Path(tempfile.mkdtemp(prefix="h422-fixture-",dir=OUT))
    (target/"DO-NOT-FLASH.txt").write_text("Disposable test identities only. No operational enrollment.")
manifest = {"fixture":not args.headers,"core":"3.3.0","images":{}}
if args.headers:
    manifest["binding"] = binding.public()
print("Artifact directory",target,flush=True)
for version in ("fg3","fg4"):
    for name in ("Room1","MainUnit"):
        source = build(work,name,witnessed=version=="fg4",headers=args.headers)
        artifact = target/(version+"-"+name+".bin")
        shutil.copyfile(source,artifact)
        manifest["images"][artifact.name] = {"bytes":artifact.stat().st_size,
                                            "sha256":hashlib.sha256(artifact.read_bytes()).hexdigest()}
(target/"manifest.json").write_text(json.dumps(manifest,indent=2))
