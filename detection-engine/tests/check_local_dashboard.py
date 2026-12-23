"""Opt-in browser verification using only test frames and a disposable database."""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

from test_fg3_commission import dashboard, exchange, KEYS, LocalViewerRuntime, setup_cfg, wire


def main():
    engine = Path(__file__).resolve().parents[1]
    build = engine/"generated/section1-web"
    with tempfile.TemporaryDirectory(dir=engine/"generated") as temp:
        path = Path(temp)
        cfg = setup_cfg(path/"test.sqlite")
        password = secrets.token_urlsafe(32)
        with LocalViewerRuntime(cfg, KEYS) as rt:
            exchange(rt, wire(1, 1, t=66), 2)
            with dashboard(rt, build, password):
                (path/"go.loopback").touch()
                subprocess.run(["node", str(engine/"tests/dashboard_browser.mjs")], check=True,
                               cwd=engine.parent, timeout=65, env=dict(os.environ,
                                   FG_TEST_DB=str(cfg.database), FG_LOCAL_ACCOUNT=password,
                                   FG_EMULATOR_SCENARIO="--local"))


if __name__ == "__main__":
    main()
