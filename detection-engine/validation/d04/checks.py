"""Offline checks only. No package installation, dependency downloads or advisory service."""
from importlib.metadata import version, PackageNotFoundError
import json
import re
import subprocess
import sys
import time
from common import ENGINE, digest, finish, start

ROOT=ENGINE.parent


def run(args):
    t=time.perf_counter()
    test=subprocess.run(args,cwd=ENGINE,timeout=90,capture_output=True,text=True,encoding="utf8",errors="replace")
    meta=dict(command=" ".join(["python" if x==sys.executable else x for x in args]),
              elapsed_s=round(time.perf_counter()-t,3),exit=test.returncode)
    print(meta,flush=True)
    if test.returncode:
        raise RuntimeError("Local suite did not pass")
    return meta,test.stdout


def dependencies():
    requirements=(ENGINE/"requirements.lock").read_text().splitlines()
    py_mismatch=[]
    for line in requirements:
        name,v=line.split("==")
        try:
            if version(name)!=v:
                py_mismatch.append(name)
        except PackageNotFoundError:
            py_mismatch.append(name)
    packages=json.loads((ROOT/"package-lock.json").read_text(encoding="utf8"))["packages"]
    ext=[v for k,v in packages.items() if k]
    mismatches=[]
    for k in ("dependencies","devDependencies"):
        for name in packages[""][k]:
            path="node_modules/"+name
            actual=json.loads((ROOT/path/"package.json").read_text(encoding="utf8"))
            if actual["version"]!=packages[path]["version"]:
                mismatches.append(name)
    return dict(pinned_python=len(requirements),python_mismatches=py_mismatch,
                npm_packages=len(ext),npm_without_integrity=sum("integrity" not in d for d in ext),
                npm_non_https=sum(not d.get("resolved","").startswith("https://") for d in ext),
                npm_install_scripts=sum(bool(d.get("hasInstallScript")) for d in ext),
                npm_direct_mismatches=mismatches)


def release():
    base=ENGINE/"generated/releases/day02-rc1"
    verified=base/"verified"
    manifest=verified/"manifest.json"
    assert digest(manifest)=="fb6e80412ec3b3180390726308761f2c0e2d4221eef50bf914c09ab99d88e1ac"
    data=json.loads(manifest.read_text())
    assert digest(verified/data["archive"])==data["sha256"]=="8c9262282bbbe692f640802c5bbea57ac4414c2db36ed1ebcb38e1c014a5fe2d"
    for name,h in data["dependencies"].items():
        assert digest(base/"wheelhouse"/name)==h
    return dict(pinned_archive=True,pinned_manifest=True,wheels=len(data["dependencies"]))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    env=start()
    checks={}
    checks["pip"],_=run([sys.executable,"-B","-m","pip","check"])
    py,output=run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider","--tb=short",
                   "tests/test_monitor.py","tests/test_commission.py","tests/test_session_status.py"])
    py["passed"]=int(re.search(r"(\d+) passed",output)[1])
    assert "skipped" not in output and "xfailed" not in output
    checks["pytest"]=py
    node,output=run(["node","--experimental-strip-types","--test","--test-reporter=tap",
                     "tests/dashboard_status.test.mjs","tests/commissioning.test.mjs"])
    for field in ["pass","fail","skipped","cancelled"]:
        node[field]=int(re.search("# "+field+r" (\d+)",output)[1])
    checks["node"]=node
    finish(env,"checks.json",dict(tests=checks,dependencies=dependencies(),release=release()))
