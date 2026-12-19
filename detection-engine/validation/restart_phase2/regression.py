"""Run the repository release checks with disposable state and synthetic credentials only."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
ENGINE = ROOT / "detection-engine"
suffix = sys.argv[1]
OUT = Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
PY = [sys.executable, "-B"]
rows = {}


def run(label, args, cwd, timeout=800):
    start = time.perf_counter()
    print("Running", label, flush=True)
    try:
        p = subprocess.run(args, env=env, cwd=cwd, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        data, code = p.stdout.decode("utf8", "replace"), p.returncode
    except subprocess.TimeoutExpired:
        data, code = "test timeout", 124
    counts = re.findall(r"\b\d+ passed\b|\b\d+ failed\b|\b\d+ skipped\b|# (?:pass|fail|skipped) \d+", data)
    rows[label] = dict(exit=code, wall_s=round(time.perf_counter()-start, 3), counts=counts,
        loopback_checks=data.count("Verified TCP listeners:"), ports_released="ports released" in data)
    print(label, rows[label], flush=True)
    if code:
        print("\n".join(line[:180] for line in data.splitlines() if re.search(
            r"(^E +|^FAILED|Error|error|failure|timeout|fatal|assertion|DevTools|exited)",line,re.I))[-3000:],flush=True)


with tempfile.TemporaryDirectory(prefix="fg3-tests-",dir=ENGINE/"generated") as scratch:
    work = Path(scratch)
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(
        ("GCLOUD","GOOGLE","FIREBASE","FIRESTORE","FIREGUARD","FG_", "CLOUDSDK", "GCP_", "NODE_OPTIONS"))}
    home = work/"empty-sdk"
    home.mkdir()
    for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_CONFIG_HOME","CLOUDSDK_CONFIG"):
        env[key] = str(home)
    env.update(PYTHONPATH=str(ENGINE/"src"), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               NO_UPDATE_NOTIFIER="1", CI="true", npm_config_offline="true",
               npm_config_audit="false", FIREBASE_CLI_DISABLE_USAGE="1")
    if suffix in ("python", "continuity", "unit"):
        for label, path in (("python","tests"),("continuity","tools/check_continuity.py")):
            if suffix in (label, "unit"):
                run(label, PY+["-m","pytest","-q","-p","no:cacheprovider","--tb=short",path],ENGINE)
    elif suffix.startswith("web"):
        run("pip", PY+["-m","pip","check"], ENGINE)
        run("npm", ["npm.cmd","ls","--depth=0"],ROOT)
        run("node",["node","--experimental-strip-types","--test","--test-reporter=tap",
              *["tests/"+n+".test.mjs" for n in ("dashboard","dashboard_status","commissioning")]], ENGINE)
        run("typescript",["node","node_modules/typescript/bin/tsc","--noEmit"],ROOT)
        # Copy only tracked sources and new modules. Never copy credentials, SDK homes or private DBs.
        repo = work/"repo"
        files = subprocess.check_output(["git","ls-files","-z"], cwd=ROOT).decode().split("\0")[:-1]
        for name in set(files) | {p.relative_to(ROOT).as_posix() for p in (ENGINE/"src/detection_engine").glob("*.py")}:
            dest = repo/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(ROOT/name, dest)
        env["PYTHONPATH"] = str(repo/"detection-engine/src")
        cache = Path("detection-engine/generated/firebase")
        (repo/cache).mkdir(parents=True)
        links = []
        try:
            for name in (Path("node_modules"), cache/"emulators", cache/"jdk-25.0.5.1+2"):
                subprocess.run(["cmd.exe","/d","/c","mklink","/J",str(repo/name),str(ROOT/name)],
                               check=True,stdout=subprocess.PIPE)
                links.append(repo/name)
            run("vite", ["node","node_modules/vite/bin/vite.js","build"],repo)
            # CLI has no real user profile. All required packages are already cached.
            env.update(HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                       NO_PROXY="127.0.0.1,localhost")
            # Restore Windows directory discovery only for the blank, isolated
            # browser process. Every SDK process retains the empty SDK profile.
            # Keep the temporary user-data directory outside the SDK home.
            browser = repo/"detection-engine/tests/dashboard_browser.mjs"
            js = browser.read_text(encoding="utf8")
            env["FG_TEST_PROFILE_PARENT"]=str(work)
            win = {k: os.environ[k] for k in ("USERPROFILE","LOCALAPPDATA","APPDATA")}
            js = js.replace("dirname(process.env.FG_TEST_DB), 'chrome-'",
                            "process.env.FG_TEST_PROFILE_PARENT, 'chrome-'")
            js = js.replace("windowsHide:true, stdio:'ignore'",
                            "windowsHide:true, stdio:'ignore', env:{...process.env,..."+json.dumps(win)+"}")
            browser.write_text(js,encoding="utf8")
            for label in ("operational-rules","dashboard"):
                run(label, PY+["detection-engine/tools/check_firebase.py","--"+label],repo)
        finally:
            for link in links:
                if link.is_junction() and link.parent.is_relative_to(repo):
                    link.rmdir()
    else:
        raise ValueError("unknown suite")
with (OUT/(suffix+".json")).open("x") as f:
    json.dump(rows,f,indent=2)
sys.exit(int(any(v["exit"] for v in rows.values())))
