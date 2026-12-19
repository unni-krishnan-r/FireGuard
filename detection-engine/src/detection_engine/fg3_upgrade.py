"""Explicit, copy-only FG3 v4 → v5 upgrade of a sealed offline snapshot."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from .monitor import Monitor
from .proof import Gate
from .proof_store import ProofStore
from .restart import RestartRuntime


class _SourceReader(ProofStore):
    # Validation, new tables, cold reference seeds and version change share
    # SQLite's startup transaction. Never construct this reader on the original.
    version = 4


def _sealed(path):
    return path.is_file() and not any(Path(str(path)+s).exists() for s in ("-wal", "-journal", "-shm"))


def upgrade_v4(snapshot: Path, expected_sha256: str, cfg, keys, *, reviewers=None):
    """Publish a fresh v5 path only after two successful compatibility checks.

    The caller supplies a closed, independently hashed, offline v4 backup and the
    original configuration with only database changed to the fresh destination.
    No fallback for v1-v3, changed trust or changed learning/telemetry policy.
    """
    target = cfg.database
    if (not target or not cfg.continuity or not cfg.binding or cfg.binding.destination
            or cfg.protect_telemetry or set(keys) != set(cfg.binding.rooms)
            or not _sealed(snapshot) or not target.parent.is_dir()
            or snapshot.resolve() == target.resolve()):
        raise ValueError("sealed FG3 snapshot and distinct target required")
    if any(os.path.lexists(str(target)+s) for s in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError("fresh destination required")
    Gate(keys)
    if shutil.disk_usage(target.parent).free < 3*snapshot.stat().st_size+16*1024**2:
        raise OSError("insufficient staging space")
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="fg3-upgrade-") as tmp:
        work = Path(tmp)/"candidate.sqlite"
        with snapshot.open("rb") as src, work.open("xb") as dest:
            shutil.copyfileobj(src, dest)
            dest.flush()
            os.fsync(dest.fileno())
        with work.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected_sha256 or not _sealed(snapshot):
                raise ValueError("snapshot digest or state mismatch")
        with closing(sqlite3.connect(work)) as db:
            if (db.execute("PRAGMA user_version").fetchone() != (4,) or
                    db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('view','trigger')").fetchone()):
                raise ValueError("unrecognized FG3 snapshot")
        from dataclasses import replace
        policy = (cfg.mode, cfg.review_policy, cfg.trusted_sha256 if cfg.mode=="hybrid" else None,
                  cfg.telemetry_every)
        with closing(_SourceReader(work, Monitor(cfg.settings), cfg.outbox_limit,
                                  binding=cfg.binding, keys=keys, policy=policy, reviewers=reviewers)):
            pass
        with RestartRuntime(replace(cfg,database=work), keys, reviewers=reviewers) as runtime:
            if runtime.store.db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("invalid upgraded database")
        if not _sealed(work):
            raise ValueError("incomplete upgrade checkpoint")
        # Atomic no-clobber publication on the same filesystem. Fail closed if unavailable.
        os.link(work, target)
