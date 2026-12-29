"""Two independent local signatures for disposition of historical evidence only."""
import json
import re
import time

from .delivery import encode, fingerprint
from .proof import Observation, decode_frame, order

DOMAIN = b"FireGuard FG3 review v1\0"
HEX64 = re.compile("[a-f0-9]{64}")
REASONS = {"ack": ("investigating",), "reconcile": ("site_checked", "incident_correlated")}
OPEN = """e.unresolved=1 AND NOT EXISTS
          (SELECT 1 FROM reviews r WHERE r.revision=e.checksum AND r.action='reconcile')"""


def document(path):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)
    try:
        with path.open("rb") as f:
            body = f.read(4097)
        if len(body) <= 4096:
            obj = json.loads(body, object_pairs_hook=unique)
            if type(obj) is dict:
                return obj
    except (ValueError, OSError, RecursionError):
        pass
    raise ValueError("invalid local review file")


def roster(keys):
    if keys is None:
        return {}
    if (type(keys) is not dict or not 2 <= len(keys) <= 16 or
            any(type(k) is not str or not re.fullmatch("[a-z][a-z0-9_-]{1,31}", k)
                or type(v) is not str or not HEX64.fullmatch(v) or not int(v, 16)
                for k, v in keys.items()) or len(set(keys.values())) != len(keys)):
        raise ValueError("invalid reviewer assignment")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    for key in keys.values():
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key))
    return keys.copy()


def authenticate(keys, payload, context):
    fields = {"context", "room", "evidence", "revision", "actor", "request", "action",
              "reason", "support", "ack", "signature"}
    if (type(payload) is not dict or payload.keys() != fields or
            any(type(v) is not str or len(v) > 128 for v in payload.values()) or
            payload["actor"] not in keys or payload["context"] != context or
            payload["reason"] not in REASONS.get(payload["action"], ()) or
            any(not HEX64.fullmatch(payload[k]) or not int(payload[k], 16)
                for k in ("request", "revision", "support", "evidence")) or
            (payload["ack"] != "" if payload["action"] == "ack" else not HEX64.fullmatch(payload["ack"])) or
            not re.fullmatch("[0-9a-f]{128}", payload["signature"])):
        raise ValueError("invalid review request")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(keys[payload["actor"]]))
    message = {k: v for k, v in payload.items() if k != "signature"}
    try:
        key.verify(bytes.fromhex(payload["signature"]), DOMAIN + encode(message).encode())
    except InvalidSignature:
        raise ValueError("review signature rejected") from None


class Reviews:
    """Owned by the same SQLite connection as the incident and evidence tables."""

    def _init_reviews(self):
        self.db.execute("""CREATE TABLE reviews(
            position INTEGER PRIMARY KEY, request TEXT UNIQUE, revision TEXT, action TEXT,
            payload TEXT, witness TEXT, logged_ns INTEGER, chain TEXT,
            UNIQUE(revision,action))""")
        self.db.execute("CREATE TABLE review_head(id INTEGER PRIMARY KEY CHECK(id=1), "
                        "session INTEGER, total INTEGER, chain TEXT, checksum TEXT)")
        self.db.execute("INSERT INTO review_head VALUES(1,0,0,?,?)",
                        (self.context, fingerprint(encode([0, 0, self.context]))))

    def _set_head(self, session, n, chain):
        fields = [session, n, chain]
        if self.db.execute("UPDATE review_head SET session=?,total=?,chain=?,checksum=? WHERE id=1",
                           (*fields, fingerprint(encode(fields)))).rowcount != 1:
            raise ValueError("missing review head")

    def _head(self):
        row = self.db.execute("SELECT session,total,chain,checksum FROM review_head WHERE id=1").fetchone()
        if (not row or type(row[0]) is not int or row[0] < 0 or
                fingerprint(encode(row[:-1])) != row[-1]):
            raise ValueError("damaged review head")
        return row[:3]

    def _past(self, room, raw, witness):
        if not witness:
            return False
        a, b = (decode_frame("DATA3," + text, self.binding.source, self.keys)
                for text in (raw, witness))
        return (all(isinstance(x, Observation) and x.authentic and x.room == room and
                    x.cursor.generation for x in (a, b)) and
                order(b.cursor, a.cursor) in ("historical", "retired"))

    def _check_review(self, p, row, witness, position):
        if not row or p["room"] != row[1] or not row[7]:
            raise ValueError("wrong evidence")
        if p["action"] == "ack":
            if witness is not None:
                raise ValueError("unexpected witness")
            return
        prior = self.db.execute("SELECT payload FROM reviews WHERE revision=? AND action='ack' "
                                "AND request=? AND position<?", (p["revision"], p["ack"], position)).fetchone()
        if (not prior or json.loads(prior[0])["actor"] == p["actor"] or
                row[9] not in ("pending", "superseded", "pending_duplicate") or
                not self._past(row[1], row[2], witness)):
            raise ValueError("independent acknowledgement and later verified sample required")

    def _validate_reviews(self):
        session, total, chain = self._head()
        previous, n = self.context, 0
        for record in self.db.execute("SELECT * FROM reviews ORDER BY position"):
            n += 1
            pos, request, rev, action, data, witness, _, digest = record
            p = json.loads(data)
            authenticate(self.reviewers, p, self.context)
            if (pos != n or (request, rev, action) != (p["request"], p["revision"], p["action"])
                    or data != encode(p) or fingerprint(encode([previous, *record[:-1]])) != digest):
                raise ValueError("damaged review record")
            row = self.db.execute("SELECT * FROM evidence WHERE id=?", (p["evidence"],)).fetchone()
            self._check_review(p, row, witness, pos)
            previous = digest
        if (n, previous) != (total, chain) or session >= 2**63-1:
            raise ValueError("inconsistent review journal or receiver epoch")
        self.session = session
        if not self.inspect_only:
            self.session += 1
            self._set_head(self.session, n, previous)

    def unresolved(self, room):
        return self.db.execute("SELECT count(*) FROM evidence e WHERE room=? AND " + OPEN,
                               (room,)).fetchone()[0]

    def review_cards(self, room, after=""):
        rows = self.db.execute(
            "SELECT id,cause,first_at,last_at,occurrences,checksum,"
            "(SELECT request FROM reviews WHERE revision=e.checksum AND action='ack') "
            "FROM evidence e WHERE room=? AND id>? AND " + OPEN + " ORDER BY id LIMIT 50",
            (room, after))
        return [dict(context=self.context, room=room, evidence=k, revision=rev, cause=cause,
                     occurrences=count, first_at=start, last_at=end, ack=ack or "")
                for k, cause, start, end, count, rev, ack in rows]

    def review(self, payload, pending):
        # A committed request replays its original receipt even after new observations.
        authenticate(self.reviewers, payload, self.context)
        p = payload.copy()
        data = encode(p)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute("SELECT payload,chain FROM reviews WHERE request=?",
                                  (p["request"],)).fetchone()
            if old:
                if data != old[0]:
                    raise ValueError("request id conflict")
                return old[1]
            row = self.db.execute("SELECT * FROM evidence e WHERE id=? AND checksum=? AND " + OPEN,
                                  (p["evidence"], p["revision"])).fetchone()
            if (not row or self.db.execute("SELECT 1 FROM reviews WHERE revision=? AND action=?",
                                            (p["revision"], p["action"])).fetchone()):
                raise ValueError("stale review or already acknowledged")
            session, n, chain = self._head()
            witness = None
            if p["action"] == "reconcile":
                if p["room"] in pending:
                    raise ValueError("proof outstanding")
                witness = self.db.execute("SELECT frame FROM verified WHERE room=?", (row[1],)).fetchone()[0]
            self._check_review(p, row, witness, n+1)
            record = [n+1, p["request"], p["revision"], p["action"], data, witness, time.time_ns()]
            digest = fingerprint(encode([chain, *record]))
            self.db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?,?,?)", (*record, digest))
            self._set_head(session, n+1, digest)
        return digest
