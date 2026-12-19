"""Existing offline controls covering the original schema and the Day 3 proposal."""
from pathlib import Path
import re
import subprocess
import sys
import time
from lab import ENGINE, finish, start

if __name__=="__main__":
    env=start()
    args=["-B","-m","pytest","-q","-p","no:cacheprovider","--tb=short",
          "tests/test_monitor.py","tests/test_firmware_serial.py","tests/test_day3_identity.py",
          "tests/test_day3_contract.py","tests/test_stream.py::test_framer_bounded"]
    run=subprocess.run([sys.executable,*args],cwd=ENGINE,capture_output=True,
                       text=True,encoding="utf8",errors="replace",timeout=120)
    if run.returncode:
        raise RuntimeError("Controls failed: inspect targeted suites in a disposable workspace")
    result=re.search(r"(\d+) passed.* in ([0-9.]+)s",run.stdout)
    assert result and "skipped" not in run.stdout and "xfailed" not in run.stdout
    print(result.group(0))
    finish(env,"controls.json",dict(args=args,exit=run.returncode,passed=int(result[1]),
           pytest_seconds=float(result[2]),failed=0,skipped=0))
