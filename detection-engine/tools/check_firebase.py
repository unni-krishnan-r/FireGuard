"""Run Batch H in a disposable, loopback-only Firebase Emulator Suite."""
import json
import getpass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import secrets
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "detection-engine/generated/firebase"
PROJECT = "demo-fireguard-local"
LOCAL = "127.0.0.1"
PORTS = {8080, 9099, 4400, 4500, 9150}
EXPECTED = {8080, 9099, 4400, 9150}
CHECKS = "python -m pytest -q -s --tb=short -p no:cacheprovider detection-engine/tests/firebase_checks.py"


def listeners(running):
    # Inspect all TCP listeners for the actual emulator PIDs, including extra ports.
    active = [c for c in psutil.net_connections(kind="tcp") if c.status == psutil.CONN_LISTEN]
    designated = [c for c in active if c.laddr.port in PORTS]
    if not running:
        if designated:
            raise RuntimeError("emulator ports unavailable or still open")
        return
    pids = {c.pid for c in designated}
    if None in pids or not EXPECTED <= {c.laddr.port for c in designated}:
        raise RuntimeError("required emulator listeners missing")
    owned = [c for c in active if c.pid in pids]
    if any(c.laddr.ip != LOCAL for c in owned):
        raise RuntimeError("non-loopback emulator listener, stopping")
    print("Verified TCP listeners:", sorted((c.laddr.ip, c.laddr.port) for c in owned), flush=True)


def run_phase(phase):
    env = os.environ.copy()
    env["GCLOUD_PROJECT"] = env["GOOGLE_CLOUD_PROJECT"] = PROJECT
    env["FIRESTORE_EMULATOR_HOST"] = "127.0.0.1:8080"
    env["FIREBASE_AUTH_EMULATOR_HOST"] = "127.0.0.1:9099"
    if phase != "offline":
        listeners(True)
    else:
        listeners(False)
    if os.getenv("FG_EMULATOR_SCENARIO") in ("--drill", "--check-drill"):
        subprocess.run([sys.executable, "detection-engine/tests/notification_drill.py"],
                       check=True, env=env, timeout=1000)
        listeners(True)
        return
    if os.getenv("FG_EMULATOR_SCENARIO") in ("--fg3", "--fg3-demo"):
        subprocess.run([sys.executable, "detection-engine/tests/fg3_checks.py", phase],
                       check=True, env=env, timeout=390)
        listeners(phase != "offline")
        return
    if phase == "rules":
        subprocess.run([sys.executable, "detection-engine/tests/operational_rules.py"],
                       check=True, env=env, timeout=45)
        listeners(True)
        return
    subprocess.run([sys.executable, *CHECKS.split()[1:], "-k", "test_" + phase],
                   check=True, env=env, timeout=100)
    if phase == "first":
        subprocess.run([sys.executable, *CHECKS.split()[1:-1],
                        "detection-engine/tests/firebase_v2_checks.py"],
                       check=True, env=env, timeout=100)
    if os.getenv("FG_BROWSER_CHECK") == "1":
        subprocess.run([sys.executable, "detection-engine/tools/check_dashboard.py", phase],
                       check=True, env=env, timeout=350)
    listeners(phase != "offline")


class DrillSite(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") != f"{LOCAL}:{self.server.server_port}":
            return self.send_error(403)
        super().do_GET()


def drill(cli, runner, cwd, env):
    automated = env["FG_EMULATOR_SCENARIO"] == "--check-drill"
    if not automated and not sys.stdin.isatty():
        raise RuntimeError("use a private interactive terminal")
    for role in ("USER", "OFFICER"):
        password = secrets.token_urlsafe(24) if automated else getpass.getpass(
            f"New disposable {role} emulator password (8+ characters): ")
        if len(password) < 8 or password == env.get("FG_DRILL_USER"):
            raise ValueError("use distinct disposable passwords of at least eight characters")
        env["FG_DRILL_"+role] = password
    browsers = []
    with ThreadingHTTPServer((LOCAL, 0), partial(DrillSite, directory=str(cwd/"web"))) as web:
        env["FG_DRILL_PORT"] = str(web.server_port)
        Thread(target=web.serve_forever, daemon=True).start()
        try:
            if automated:
                for role in ("user", "officer"):
                    browsers.append(subprocess.Popen(["node", "detection-engine/tests/dashboard_browser.mjs"],
                                                     env=dict(env, FG_DRILL_ROLE=role)))
            subprocess.run([*cli, runner+"first"], cwd=cwd, check=True, env=env)
        finally:
            web.shutdown()
            (cwd/"stop").touch()
            statuses = [browser.wait(timeout=60) for browser in browsers]
        if any(statuses):
            raise RuntimeError("drill browser failed")
    listeners(False)


def main():
    os.chdir(ROOT)
    if any(os.getenv(key) for key in ("GOOGLE_APPLICATION_CREDENTIALS", "FIREBASE_TOKEN")):
        raise RuntimeError("use a clean shell without credentials")
    dashboard = sys.argv[1:] == ["--dashboard"]
    rules = sys.argv[1:] == ["--operational-rules"]
    exercise = sys.argv[1:] in (["--drill"], ["--check-drill"])
    if exercise and any(os.getenv(k) for k in ("FIREBASE_CONFIG", "FIREGUARD_COMMISSION",
                                               "FIREGUARD_VIEWER_JSON", "FIREGUARD_VIEWER_ORIGIN")):
        raise RuntimeError("use a clean shell without commissioning settings")
    fg3 = exercise or sys.argv[1:] in (["--fg3"], ["--fg3-demo"])
    if len(sys.argv) > 1 and not dashboard and not rules and not fg3:
        phase = sys.argv[1]
        if phase not in ("first", "restart", "offline", "rules"):
            raise ValueError("unknown emulator phase")
        run_phase(phase)
        return
    filename = "firebase.operational.json" if rules else "firebase.json"
    cfg = json.loads((ROOT / filename).read_text())["emulators"]
    if (set(cfg) != {"auth", "firestore", "hub", "logging", "ui", "singleProjectMode"}
            or cfg["ui"]["enabled"] is not False or cfg["singleProjectMode"] is not True
            or any(cfg[name]["host"] != LOCAL or cfg[name]["port"] != port
                   for name, port in dict(auth=9099, firestore=8080, hub=4400, logging=4500).items())
            or cfg["firestore"]["websocketPort"] != 9150):
        raise RuntimeError("isolated emulator configuration required")
    java = CACHE / "jdk-25.0.5.1+2"
    if not (java / "bin/java.exe").is_file():
        raise RuntimeError("install the documented local JDK first")
    env = os.environ.copy()
    env["FG_EMULATOR_SCENARIO"] = sys.argv[1] if fg3 else ""
    env.update(FG_BROWSER_CHECK="1" if dashboard else "0",
               JAVA_HOME=str(java), JAVA_TOOL_OPTIONS="-Djava.net.preferIPv4Stack=true",
               FIREBASE_EMULATORS_PATH=str(CACHE / "emulators"), CI="true",
               FIREBASE_CLI_DISABLE_USAGE="1", NO_UPDATE_NOTIFIER="1",
               NO_PROXY="127.0.0.1,localhost", no_grpc_proxy="127.0.0.1,localhost",
               PYTHONDONTWRITEBYTECODE="1")
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), str(java / "bin"), env["PATH"]])
    cli = ["node", "node_modules/firebase-tools/lib/bin/firebase.js", "emulators:exec",
           "--config", filename, "--only", "firestore,auth", "--project", PROJECT]
    listeners(False)
    if rules:
        subprocess.run([*cli, "python detection-engine/tools/check_firebase.py rules"], check=True, env=env)
        time.sleep(.5)
        listeners(False)
        print("Operational policy emulator stopped. Test ports released.")
        return
    with tempfile.TemporaryDirectory(dir=CACHE) as work:
        env.update(FG_TEST_DB=str(Path(work) / "sender.sqlite"),
                   FG_SNAPSHOT=str(Path(work) / "snapshot.json"))
        data = str(Path(work) / "export")
        browser = None
        cwd = ROOT
        runner = "python detection-engine/tools/check_firebase.py "
        if fg3:
            # Isolate CLI logs, build, Auth data and Firestore export from older checks.
            cwd = Path(work)
            for name in (filename, "firestore.rules", "firestore.indexes.json"):
                shutil.copyfile(ROOT / name, cwd / name)
            cli[1] = str(ROOT / cli[1])
            runner = f'python "{Path(__file__).resolve()}" '
            if sys.argv[1] == "--fg3-demo":
                if not sys.stdin.isatty():
                    raise RuntimeError("interactive console required for disposable account setup")
                env["FG_LOCAL_ACCOUNT"] = getpass.getpass("New disposable emulator password (8+ characters): ")
                if len(env["FG_LOCAL_ACCOUNT"]) < 8:
                    raise ValueError("use a new disposable password of at least eight characters")
                subprocess.run([*cli, runner + "first"], cwd=cwd, check=True, env=env)
                listeners(False)
                return
            env.pop("FIREGUARD_VIEWER_JSON", None)
            env.pop("FIREGUARD_VIEWER_ORIGIN", None)
            subprocess.run(["node", "node_modules/vite/bin/vite.js", "build", "--outDir", str(cwd / "web")],
                           check=True, env=env)
            if exercise:
                return drill(cli, runner, cwd, env)
        if dashboard or fg3:
            env["FG_LOCAL_ACCOUNT"] = secrets.token_urlsafe(24)
            browser = subprocess.Popen(["node", "detection-engine/tests/dashboard_browser.mjs"],
                                       env=env)
        try:
            for phase, flag in (("first", "--export-on-exit"), ("restart", "--import")):
                subprocess.run([*cli, flag, data, runner + phase], cwd=cwd, check=True, env=env)
                time.sleep(.5)
                listeners(False)
                if phase == "first":
                    subprocess.run([sys.executable, __file__, "offline"], check=True, env=env)
        finally:
            if browser:
                Path(work, "stop").touch()
                status = browser.wait(timeout=60)
                if status and sys.exc_info()[0] is None:
                    raise RuntimeError("browser verification failed")
    print("Emulators stopped. Test ports released.")


if __name__ == "__main__":
    main()
