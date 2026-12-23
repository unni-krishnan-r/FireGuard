# Offline FG3 configuration preparation

Run from `detection-engine` with the project Python 3.13 environment. The tool
reads two local files. Keep both inputs and the staging directory in restricted
storage outside Git. Supply paths only. Never put key values in shell arguments,
file names, logs or a registration plan.

## Synthetic example

This PowerShell example runs two commands in a disposable directory. It uses a
public dummy pattern that must never be deployed. No board or port is involved.

```powershell
@'
import json, subprocess, sys, tempfile
from pathlib import Path

plan = {
    "binding": {
        "site": "test_lab", "environment": "synthetic", "gateway": "demo",
        "demo_id": "00000000-0000-4000-8000-000000000001",
        "acquisition_id": "00000000-0000-4000-8000-000000000002",
        "nodes": {"B1-F1-R1": "test-1"}
    },
    "gateway": {
        "mac": "02:00:00:00:00:AA",
        "registry": {"B1-F1-R1": "02:00:00:00:00:01"}
    },
    "stations": [
        {"room": "B1-F1-R1", "alias": "test-1", "mac": "02:00:00:00:00:01",
         "gateway_mac": "02:00:00:00:00:AA"}
    ]
}
dummy = {"acquisition_id": plan["binding"]["acquisition_id"],
         "nodes": {"test-1": (bytes([1]) * 32).hex()}}
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    for name, obj in [("plan.json", plan), ("input.json", dummy)]:
        (root / name).write_text(json.dumps(obj), encoding="utf-8")
    cmd = [sys.executable, "-B", "tools/prepare_fg3.py",
           "--plan", root / "plan.json", "--enrollment", root / "input.json"]
    subprocess.run(cmd, check=True)
    subprocess.run(cmd + ["--output", root / "bundle", "--write"], check=True)
'@ | .\.venv\Scripts\python.exe -B -
```

## File and authorization rules

- Use colon-separated six-octet station addresses. The gateway registry maps
  rooms to station MACs. Each station must independently match its room, host
  alias and gateway destination. List order determines the numbered Room slots.
  The host supports one to three rooms. The synthetic receiver requires `demo`.
- The enrollment file contains exactly the matching `acquisition_id` and a
  `nodes` map from each node alias to its unique nonzero 32-byte credential
  in lowercase hex. The tool validates supplied material. It cannot establish
  its origin, randomness, physical identity or previous use.
- Dry runs validate inputs in memory. A write requires `--write --output NEW_DIR`
  under an existing private parent. Operational bindings additionally require
  `--authorize-operational` after separate approval. This is an operator
  acknowledgement. It does not authenticate the operator.
- Output includes `firmware/MainUnit/LocalConfig.h`, one
  `firmware/RoomN/LocalConfig.h` per station, `binding.json` for `--binding`
  and private `enrollment.json` for `--restart-keys`. Header staging does
  not install firmware. Only the enrollment file contains credentials.
- The tool refuses existing output directories and writes `READY` last.
  Quarantine any incomplete bundle. The marker indicates write completion
  only. Verify storage protections and reconcile the binding, credentials,
  checkpoint and highest trusted generation before any commissioning.
  This tool never creates or modifies a generation floor or checkpoint.

## Commissioning blocker for C3-B

In the inspected Arduino ESP32 core 3.3.0, `cores/esp32/esp32-hal-misc.c`
lines 294–300, startup handles `ESP_ERR_NVS_NO_FREE_PAGES` and
`ESP_ERR_NVS_NEW_VERSION_FOUND` by attempting to erase the default NVS
partition and retrying initialization. This can happen before sketch setup.
Keep physical enrollment and deployment blocked until both provisioning and
runtime startup paths preserve trusted state and stop safely on these errors.
Never infer a zero floor or allow a missing credential to trigger automatic
re-enrollment. ESP1 electrical clearance and separate device authorization
remain prerequisites.
