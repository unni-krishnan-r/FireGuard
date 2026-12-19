"""Shared access to pinned offline fixtures and exclusive result writer."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
P3=HERE.parent/"release_phase3"
P2=HERE.parent/"restart_phase2"
sys.path[:0]=[str(P2),str(P3)]
from support import (BIND, KEYS, R, ROOMS, SRC, ROOT, MODEL, PIN, RestartRuntime, config,
                     finish, item, peak, reply, send, tick, wire)
