"""Read-only evidence for a closed FireGuard checkpoint. Never starts a sender."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

from .delivery import _checked, _pending, encode, fingerprint


def _sealed(path):
    if not path.is_file() or any(Path(str(path) + suffix).exists()
                                 for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("closed, checkpointed database required")
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def inspect(path, receipts=None):
    path = Path(path).resolve(strict=True)
    stamp = _sealed(path)
    if receipts is None:
        receipts = {}
    if not isinstance(receipts, dict):
        raise ValueError("expected receipt map")
    # immutable is only for a sealed snapshot. Even mode=ro alone may create WAL sidecars.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        version, = db.execute("PRAGMA user_version").fetchone()
        if version not in (1, 2) or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("unsupported or damaged checkpoint")
        sources = {}
        for key, body, checksum in db.execute("SELECT id,body,checksum FROM rooms"):
            identity = _checked(body, checksum)["key"]
            if fingerprint(encode(identity)) != key:
                raise ValueError("invalid room")
            sources[fingerprint(encode(identity[:2]))[:16], identity[2]] = identity
        report = _scan(db, version, sources, receipts)
    if stamp != _sealed(path):
        raise ValueError("checkpoint changed")
    return report


def _scan(db, version, sources, receipts):
    counts = dict(dead=0, pending=0, deferred=0, blocked=0, blocked_incidents=0, conflicts=0)
    events, fences = [], {}
    oldest = None
    extra = "position,priority,deferred,scope,since" if version == 2 else "rowid,NULL,0,NULL,NULL"
    previous = 0
    for row in db.execute("SELECT id,body,checksum,attempts,due,dead," + extra +
                          " FROM pending ORDER BY 7"):
        key, body, checksum, attempts, due, dead, pos, lane, deferred, scope, since = row
        msg = json.loads(body)
        _pending(row[:6], sources, msg["config"])
        kind, payload = msg["kind"], msg["payload"]
        if version == 2:
            if (pos <= previous or lane != int(kind == "telemetry")
                    or scope != msg["stream"] + "/" + msg["room"]
                    or deferred and (attempts or dead) or not 0 < since < float("inf")):
                raise ValueError("invalid scheduling metadata")
            previous = pos
            oldest = since if oldest is None else min(since, oldest)
        state = "dead" if dead else "deferred" if deferred else "pending"
        counts[state] += 1
        blocker = fences.get(scope) if lane == 0 and not dead else None
        if blocker:
            counts["blocked"] += 1
            counts["blocked_incidents"] += int(kind == "incident")
        if lane == 0 and dead:
            fences.setdefault(scope, key)
        match = "unverified"
        if key in receipts:
            receipt = receipts[key]
            remote = _checked(receipt["body"], receipt["checksum"])
            if remote["idempotency_key"] != key:
                raise ValueError("receipt identity mismatch")
            match = "identical" if receipt["body"] == body else "conflict"
            counts["conflicts"] += int(match == "conflict")
        reason = ("terminal rejection or retry limit" if dead else
                  "failed attempt" if attempts else None)
        events.append(dict(key=key, checksum=checksum, room=msg["room"], stream=msg["stream"],
                           kind=kind, action=payload.get("action"), state=state, receipt=match,
                           failed_attempts=attempts, stored_due=due if attempts else None,
                           reason=reason, blocked_by=blocker))
    intervention = []
    if counts["dead"] or counts["conflicts"]:
        intervention.append("Preserve checkpoint and receiver evidence. Compare keys and checksums "
                            "with the operator. Escalate for controller disposition before any replay.")
    if counts["deferred"] or counts["pending"]:
        intervention.append("Check delivery capacity, worker, connectivity and logs. Monitor drain.")
    return dict(version=version, counts=counts, events=events, intervention=intervention,
                oldest_outstanding_age_s=None if oldest is None else max(0, time.time()-oldest),
                limitations="Exact failure causes and attempt timeline are not persisted. "
                            "Age uses local wall time since staging or migration. "
                            "Conflicts require matching receipt evidence.")


def summary(report):
    c = report["counts"]
    age = report["oldest_outstanding_age_s"]
    yield f"SQLite v{report['version']} | " + " | ".join(f"{k} {v}" for k, v in c.items())
    yield "Oldest outstanding age: " + ("unavailable" if age is None else f"{age:.1f}s")
    yield report["limitations"]
    for row in report["events"]:
        if row["state"] == "dead" or row["blocked_by"] or row["failed_attempts"] or row["receipt"] == "conflict":
            yield ("{state} {key} {room} {kind} {action} | blocked by {blocked_by} | "
                   "{failed_attempts} failed, stored due {stored_due} | {reason} | receipt {receipt}").format(**row)
    yield from report["intervention"] or ["No intervention indicated by these rows."]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--receipts", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        receipts = json.loads(args.receipts.read_text(encoding="utf8")) if args.receipts else {}
        report = inspect(args.db, receipts)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, IndexError):
        parser.exit(2, "Unavailable. Check closed checkpoint, version, integrity and receipt evidence.\n")
    print(json.dumps(report) if args.json else "\n".join(summary(report)))


if __name__ == "__main__":
    main()
