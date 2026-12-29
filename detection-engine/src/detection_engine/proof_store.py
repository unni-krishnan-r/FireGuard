"""Local-only FG3 checkpoint. v1/v2 stores cannot be silently upgraded or re-opened."""
from dataclasses import asdict
import hmac
import json

from .delivery import encode, fingerprint
from .outbox_v2 import ContinuityStore
from .proof import Observation, decode_frame, mac
from .review import Reviews, roster
from .recovery import Recovery
from .references import init_references, restore_references, stage_reference


class ProofStore(Reviews, ContinuityStore):
    version = 5

    def __init__(self, path, monitor, limit, *, binding, keys, policy, reviewers=None, inspect_only=False):
        self.binding = binding
        self.keys = keys
        self.heads = {}
        self.staged = None
        self.monitor = monitor
        self.reviewers = roster(reviewers)
        self.context = fingerprint(encode([binding.public(), asdict(monitor.cfg), policy, self.reviewers,
            {r: mac(k, b"FG3 enrollment check").hex() for r, k in keys.items()}]))
        super().__init__(path, monitor, limit, binding=binding, inspect_only=inspect_only)

    def _initialize(self):
        super()._initialize()
        self.db.execute("CREATE TABLE verified(room TEXT PRIMARY KEY, frame TEXT, checksum TEXT NOT NULL)")
        for room in self.binding.rooms:
            self.db.execute("INSERT INTO verified VALUES(?,NULL,?)", (room, self._digest(room, None)))
        self.db.execute("""CREATE TABLE evidence(
            id TEXT PRIMARY KEY, room TEXT NOT NULL, body TEXT NOT NULL, cause TEXT NOT NULL,
            first_at REAL NOT NULL, last_at REAL NOT NULL, occurrences INTEGER NOT NULL,
            critical INTEGER NOT NULL, unresolved INTEGER NOT NULL, first_cause TEXT NOT NULL,
            checksum TEXT NOT NULL)""")
        self._init_reviews()
        self.db.execute("CREATE INDEX unresolved_room ON evidence(room,unresolved)")
        self.db.execute("CREATE TABLE evidence_count(singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
                        "total INTEGER NOT NULL)")
        self.db.execute("INSERT INTO evidence_count VALUES(1,0)")
        self._init_checkpoint()

    def _init_checkpoint(self, *, migrated=False):
        init_references(self, migrated=migrated)
        # Separate seals keep the original v4 evidence revisions and reviewer signatures valid.
        self.db.execute("CREATE TABLE evidence_seals(id TEXT PRIMARY KEY, seal TEXT NOT NULL)")
        self.db.execute("CREATE TABLE audit_seal(id INTEGER PRIMARY KEY CHECK(id=1), seal TEXT NOT NULL)")
        for key, room, revision in self.db.execute("SELECT id,room,checksum FROM evidence"):
            self._bind_revision(key, room, revision)
        self._seal_audit()
        self.db.execute("CREATE TABLE recovery(room TEXT PRIMARY KEY, body TEXT NOT NULL, seal TEXT NOT NULL)")
        for room in self.binding.rooms:
            self._save_recovery(room)

    def _revision_seal(self, key, room, revision):
        payload = encode([self.context, key, room, revision]).encode()
        return mac(self.keys[room], b"FG3 revision v1\0"+payload).hex()

    def _bind_revision(self, key, room, revision):
        self.db.execute("INSERT OR REPLACE INTO evidence_seals VALUES(?,?)",
                        (key, self._revision_seal(key, room, revision)))

    def _audit_digest(self):
        total, = self.db.execute("SELECT total FROM evidence_count WHERE singleton=1").fetchone()
        data = encode([self.context, total, self._head()]).encode()
        return mac(self.keys[min(self.keys)], b"FG3 audit v1\0"+data).hex()

    def _seal_audit(self):
        self.db.execute("INSERT OR REPLACE INTO audit_seal VALUES(1,?)", (self._audit_digest(),))

    def _set_head(self, session, n, chain):
        super()._set_head(session, n, chain)
        if self.version == 5:
            self._seal_audit()

    def _seal(self, room, body):
        key = self.binding.source
        identity = fingerprint(encode([key.name, key.synthetic, room]))
        room_row = self.db.execute("SELECT checksum FROM rooms WHERE id=?", (identity,)).fetchone()
        cursor = self.db.execute("SELECT checksum FROM verified WHERE room=?", (room,)).fetchone()
        payload = encode([self.context, room, room_row, cursor, body])
        return mac(self.keys[room], b"FG3 recovery v1\0" + payload.encode()).hex()

    def _save_recovery(self, room):
        state = self.monitor.rooms.get((self.binding.source, room))
        guard = state.recovery if state else Recovery()
        body = encode([guard.candidate, guard.link])
        self.db.execute("INSERT OR REPLACE INTO recovery VALUES(?,?,?)", (room, body, self._seal(room, body)))

    def _restore_recovery(self):
        seen = set()
        for room, body, seal in self.db.execute("SELECT * FROM recovery"):
            if (room not in self.keys or room in seen or type(body) is not str or len(body) > 256
                    or not hmac.compare_digest(seal, self._seal(room, body))):
                raise ValueError("invalid recovery seal")
            seen.add(room)
            state = self.monitor.rooms.get((self.binding.source, room))
            guard = Recovery.restore(json.loads(body), state)
            if state:
                state.recovery = guard
        if seen != set(self.keys):
            raise ValueError("missing recovery checkpoint")

    def _digest(self, room, raw):
        return fingerprint(encode([self.context, room, raw]))

    def _validate_storage(self):
        super()._validate_storage()
        rooms = set()
        for room, raw, digest in self.db.execute("SELECT * FROM verified"):
            if room not in self.binding.rooms or digest != self._digest(room, raw):
                raise ValueError("invalid verified identity")
            rooms.add(room)
            state = self.monitor.rooms.get((self.binding.source, room))
            history = self.monitor.tracker.histories.get((self.binding.source, room))
            if raw is None:
                if history or (state and state.last is not None):
                    raise ValueError("missing verified identity")
                continue
            record = decode_frame("DATA3," + raw, self.binding.source, self.keys)
            if (not isinstance(record, Observation) or not record.authentic or room != record.room
                    or not record.cursor.generation or not history or history.head != record.cursor.seq
                    or not state or state.last is None):
                raise ValueError("verified identity mismatch")
            self.heads[room] = record.cursor
        if rooms != set(self.binding.rooms):
            raise ValueError("missing FG3 enrollment")
        count = 0
        for row in self.db.execute("SELECT * FROM evidence"):
            count += 1
            if (row[1] not in rooms or row[0] != self._digest(row[1], row[2])
                    or fingerprint(encode(row[:-1])) != row[-1] or row[8] not in (0, 1)):
                raise ValueError("damaged FG3 evidence")
        if self.db.execute("SELECT * FROM evidence_count").fetchall() != [(1, count)]:
            raise ValueError("missing FG3 evidence")
        if self.version == 5:
            if (self.db.execute("SELECT count(*) FROM evidence_seals").fetchone() != (count,)
                    or self.db.execute("SELECT * FROM audit_seal").fetchall() != [(1, self._audit_digest())]):
                raise ValueError("damaged FG3 audit seal")
            for key, room, revision, seal in self.db.execute(
                    "SELECT e.id,e.room,e.checksum,s.seal FROM evidence e LEFT JOIN evidence_seals s ON e.id=s.id"):
                if not seal or not hmac.compare_digest(seal, self._revision_seal(key, room, revision)):
                    raise ValueError("damaged FG3 evidence seal")
        self._validate_reviews()
        if self.version == 4:
            # Only the explicit v4 copy migrator uses this subclass version.
            self._init_checkpoint(migrated=True)
            self.db.execute("PRAGMA user_version=5")
        self._restore_recovery()
        restore_references(self)

    def commit(self, monitor, key, messages):
        self._committing_room = key[1]
        try:
            super().commit(monitor, key, messages)
        finally:
            self._committing_room = None

    def _stage(self, messages):
        counts = super()._stage(messages)
        if self.staged:
            sample, critical = self.staged
            room, raw = sample.room, sample.raw.hex()
            if self.db.execute("UPDATE verified SET frame=?,checksum=? WHERE room=?",
                               (raw, self._digest(room, raw), room)).rowcount != 1:
                raise ValueError("missing FG3 enrollment")
            if critical:
                key = self._digest(room, raw)
                row = self.db.execute("SELECT * FROM evidence WHERE id=?", (key,)).fetchone()
                if not row or not row[7]:
                    raise ValueError("missing critical evidence")
                self._write((*row[:3], "verified", *row[4:8], 0, row[9]))
            stage_reference(self, sample)
        self._save_recovery(self._committing_room)
        return counts

    def _write(self, row):
        revision = fingerprint(encode(row))
        self.db.execute("INSERT OR REPLACE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (*row, revision))
        self._bind_revision(row[0], row[1], revision)

    def preserve(self, room, raw, cause, at, critical):
        """Durable before challenge. Repeated identical bodies coalesce without losing counts."""
        key = self._digest(room, raw)
        with self.db:
            row = self.db.execute("SELECT * FROM evidence WHERE id=?", (key,)).fetchone()
            if row:
                self._write((*row[:5], float(at), row[6]+1, *row[7:10]))
            else:
                unresolved = int(critical and cause not in ("retired", "historical", "duplicate"))
                self._write((key, room, raw, cause, float(at), float(at), 1, int(critical), unresolved, cause))
                if self.db.execute("UPDATE evidence_count SET total=total+1 WHERE singleton=1").rowcount != 1:
                    raise ValueError("missing FG3 evidence counter")
                self._seal_audit()
