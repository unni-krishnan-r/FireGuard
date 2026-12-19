from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "restart_phase2"))
from support import (BIND, KEYS, R, ROOMS, ROOT, SRC, RestartRuntime, config,
                     finish, item, peak, reply, send, tick, wire, verify)
