"""Offline, explicit v1 migration. Never replace an existing restoration target."""
import argparse
from contextlib import closing
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3

from .outbox_v2 import VERSION, upgrade_schema
from .delivery import Store, encode
from .monitor import Monitor
from .settings import Polarity, Settings


def _digest(db):
    h = hashlib.sha256()
    for query in ("SELECT signature FROM config", "SELECT * FROM rooms ORDER BY id",
                  "SELECT rowid,id,body,checksum,attempts,due,dead FROM pending ORDER BY rowid"):
        for row in db.execute(query):
            h.update(encode(row).encode())
    return h.hexdigest()


def _validate_copy(db, expected):
    if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or db.execute("PRAGMA user_version").fetchone() != (1,)
            or _digest(db) != expected):
        raise ValueError("backup verification failed")


def _snapshot(source, target, expected):
    if any(Path(str(target)+suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise FileExistsError("choose a clean backup or restore destination")
    with target.open("xb"):
        pass
    with closing(sqlite3.connect(target)) as out:
        source.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")
        _validate_copy(out, expected)
    with target.open("rb+") as stream:
        os.fsync(stream.fileno())
    with closing(sqlite3.connect(target.resolve().as_uri()+"?mode=ro", uri=True)) as check:
        _validate_copy(check, expected)


def restore(backup: Path, target: Path, expected: str):
    """Restore to a fresh path from the verified pre-migration snapshot."""
    with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro", uri=True)) as source:
        _validate_copy(source, expected)
        _snapshot(source, target, expected)


def migrate(path: Path, backup: Path, settings: Settings):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("existing v1 checkpoint required")
    if backup.exists():
        raise FileExistsError("backup must be a fresh path")
    with closing(Store(path, Monitor(settings))) as owner:
        db = owner.db
        size = db.execute("PRAGMA page_count").fetchone()[0] * db.execute(
            "PRAGMA page_size").fetchone()[0]
        same = path.parent.stat().st_dev == backup.parent.stat().st_dev
        margin = 16 * 1024**2
        if (shutil.disk_usage(path.parent).free < (3 + int(same))*size + margin
                or shutil.disk_usage(backup.parent).free < size + margin):
            raise OSError("insufficient migration or backup headroom")
        original = _digest(db)
        _snapshot(db, backup, original)
        # A durable sidecar allows restore even if the process dies mid-upgrade.
        with Path(str(backup)+".sha256").open("x", encoding="ascii") as stream:
            stream.write(original+"\n")
            stream.flush()
            os.fsync(stream.fileno())
        with db:
            db.execute("BEGIN IMMEDIATE")
            upgrade_schema(db)
            if _digest(db) != original:
                raise ValueError("migration changed checkpoint contents")
            db.execute(f"PRAGMA user_version={VERSION}")
    return original


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    upgrade = commands.add_parser("migrate")
    upgrade.add_argument("--db", required=True, type=Path)
    upgrade.add_argument("--backup", required=True, type=Path)
    upgrade.add_argument("--optical", choices=tuple(Polarity), required=True)
    upgrade.add_argument("--capacity", type=int, default=Settings.capacity)
    rollback = commands.add_parser("restore")
    rollback.add_argument("--backup", required=True, type=Path)
    rollback.add_argument("--target", required=True, type=Path)
    args = p.parse_args()
    if args.action == "migrate":
        print("Verified v1 snapshot and migrated to v2", migrate(
            args.db, args.backup, Settings(polarity=Polarity(args.optical), capacity=args.capacity)))
    else:
        expected = Path(str(args.backup)+".sha256").read_text(encoding="ascii").strip()
        restore(args.backup, args.target, expected)
        print("Restored v1 snapshot to a fresh path")


if __name__ == "__main__":
    main()
