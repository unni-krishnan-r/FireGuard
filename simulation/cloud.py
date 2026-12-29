"""Start the demo project in a fresh directory to preserve prior emulator evidence."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "detection-engine/tools"))
from check_firebase import CACHE, PROJECT, listeners

mode = sys.argv[1]
if mode in ("serve", "test", "readiness", "accounts", "push"):
    listeners(True)
    if mode == "push":
        subprocess.run([sys.executable,"-B","detection-engine/tests/push_check.py"],cwd=root,check=True,timeout=130)
    elif mode == "accounts":
        subprocess.run(["node", "detection-engine/tests/accounts.mjs"], cwd=root, check=True, timeout=150)
    elif mode == "readiness":
        os.environ["FG_BUILDING_BROWSER"] = "1"
        subprocess.run([sys.executable, "-B", "detection-engine/tests/operational_rules.py"], cwd=root, check=True)
        subprocess.run([sys.executable, "-B", "detection-engine/tests/building_checks.py"], cwd=root, check=True)
    elif mode == "test":
        subprocess.run(["node", "simulation/cloud-check.mjs"], cwd=root, check=True)
        subprocess.run(["node", "simulation/browser.mjs", "--cloud"], cwd=root, check=True)
    else:
        subprocess.run(["node", "simulation/server.mjs", "--cloud"], cwd=root, check=True)
else:
    listeners(False)
    java = CACHE / "jdk-25.0.5.1+2"
    env = dict(os.environ, JAVA_HOME=str(java), JAVA_TOOL_OPTIONS="-Djava.net.preferIPv4Stack=true",
               FIREBASE_EMULATORS_PATH=str(CACHE / "emulators"), CI="true",
               FIREBASE_CLI_DISABLE_USAGE="1", NO_UPDATE_NOTIFIER="1",
               NO_PROXY="127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE="1")
    for key in ("GOOGLE_APPLICATION_CREDENTIALS", "FIREBASE_TOKEN", "FIREBASE_CONFIG"):
        env.pop(key, None)
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), str(java/"bin"), env["PATH"]])
    action = {"--test":"test", "--serve":"serve", "--readiness":"readiness", "--accounts":"accounts", "--push":"push"}[mode]
    operational = action in ("readiness", "accounts", "push")
    config = "firebase.operational.json" if operational else "firebase.json"
    rules = "firestore.operational.rules" if operational else "firestore.rules"
    with tempfile.TemporaryDirectory(prefix="fireguard-cloud-") as work:
        for filename in (config,rules,"firestore.indexes.json"):
            shutil.copyfile(root/filename, Path(work)/filename)
        if operational:
            from prepare_hosted import render
            inventory=(root/"simulation/inventory.example.json").read_text()
            if action in ("push","accounts"):
                # Exercise the combined release template. SDKs still use demo-fireguard-local only.
                inventory=inventory.replace("fg-example","fireguard-2027")
            policy,_ = render(inventory)
            (Path(work)/rules).write_text(policy)
        subprocess.run(["node", str(root/"node_modules/firebase-tools/lib/bin/firebase.js"),
                        "emulators:exec","--config",config,"--only","firestore,auth","--project",PROJECT,
                        f'python -B "{Path(__file__).resolve()}" {action}'],cwd=work,env=env,check=True)
