"""Disposable relay test. No board, private files, project login or hosted APIs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from check_firebase import ROOT, CACHE, PROJECT

if any(os.getenv(key) for key in ("GOOGLE_APPLICATION_CREDENTIALS", "FIREBASE_TOKEN",
                                  "FIREBASE_CONFIG", "FIREGUARD_COMMISSION")):
    sys.exit("Use an isolated shell.")
config = "firebase.relay.json"
services = json.loads((ROOT/config).read_text())["emulators"]
if any(services[name] != dict(host="127.0.0.1", port=port) for name, port in
       dict(auth=9099, database=9000, logging=4500, hub=4400).items()):
    sys.exit("Local emulator addresses required.")
java = CACHE/"jdk-25.0.5.1+2"
env = dict(os.environ, JAVA_HOME=str(java), JAVA_TOOL_OPTIONS="-Djava.net.preferIPv4Stack=true",
           FIREBASE_EMULATORS_PATH=str(CACHE/"emulators"), FG_RELAY_CHECK=PROJECT,
           FIREBASE_CLI_DISABLE_USAGE="1", CI="true", NO_UPDATE_NOTIFIER="1",
           NO_PROXY="127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE="1")
env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), str(java/"bin"), env["PATH"]])
with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
    for name in (config, "database.fg3.rules.json"):
        shutil.copyfile(ROOT/name, Path(tmp)/name)
    policy = Path(tmp)/"database.fg3.rules.json"
    rules = json.loads((ROOT/"database.fg4.rules.json").read_bytes())
    assert rules["rules"]["fg3"] == json.loads(policy.read_bytes())["rules"]["fg3"]
    from prepare_hosted import render
    inventory = json.loads((ROOT/"simulation/inventory.example.json").read_bytes())
    inventory["bindings"][0].update(nodes={"B41-F1-R1":"node0"},
                                    acquisition_id="00000000-0000-4000-8000-000000000002")
    _, pinned = render(json.dumps(inventory),witnessed=True)
    policy.write_text(json.dumps(pinned))
    subprocess.run(["node", str(ROOT/"node_modules/firebase-tools/lib/bin/firebase.js"),
                    "emulators:exec", "--only", "database,auth", "--config", config,
                    "--project", PROJECT, 'python -B -m pytest -q -p no:cacheprovider --tb=short "'
                    +str(ROOT/"detection-engine/tests/relay_checks.py")+'"'],
                   env=env, cwd=tmp, timeout=110, check=True)
