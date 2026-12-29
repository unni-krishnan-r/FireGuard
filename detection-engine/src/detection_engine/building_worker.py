"""Optional single-consumer projection queue, independent of the FG3 receiver and its ACKs.

The caller supplies a pre-authorized writer. No service, network or credential discovery
starts on import. Only an authenticated upstream change source should call submit().
"""
import re
import sqlite3
import time

from google.api_core import exceptions as api

from .building_bridge import require, routes, synchronize
from .delivery import encode, fingerprint
from .firestore_emulator import FirestoreEmulator
from .operational import OperationalFirestore


class ProjectionWorker:
    def __init__(self, path, sdk, inventory=None, *, now=time.time):
        self.sdk = sdk
        self.now = now
        binding = sdk.binding
        if binding.source.synthetic:
            require(type(sdk) is FirestoreEmulator and inventory is None)
        else:
            require(type(sdk) is OperationalFirestore and not sdk.reporting and binding.relay
                    and routes(inventory).get(binding.acquisition_id) == binding)
        sdk.guard()
        self.prefix = f"projects/{sdk.client.project}/databases/(default)/documents/{sdk.scope}/events/"
        self.identity = fingerprint(encode([self.prefix,binding.public()]))
        # No implicit adoption of an existing, unrelated SQLite file.
        fresh = not path.exists()
        if fresh:
            path.touch(exist_ok=False)
        self.db = sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=rw",uri=True)
        try:
            self.db.execute("PRAGMA trusted_schema=OFF")
            self.db.execute("PRAGMA synchronous=FULL")
            with self.db:
                if fresh:
                    self.db.execute("CREATE TABLE projection(scope TEXT PRIMARY KEY)")
                    self.db.execute("INSERT INTO projection VALUES(?)",(self.identity,))
                    self.db.execute("""CREATE TABLE jobs(
                        id TEXT PRIMARY KEY, attempts INTEGER NOT NULL, due REAL NOT NULL
                    ) STRICT""")
                self.check()
        except BaseException:
            self.close()
            raise

    def check(self):
        self.sdk.guard()
        require(self.db.execute("SELECT scope FROM projection").fetchall() == [(self.identity,)])

    def submit(self, document):
        self.check()
        require(document.startswith(self.prefix))
        key = document[len(self.prefix):]
        require(re.fullmatch("[a-f0-9]{64}",key))
        with self.db:
            self.db.execute("INSERT INTO jobs VALUES(?,0,0) ON CONFLICT(id) DO NOTHING",(key,))

    def poll(self, after=None):
        """One job per call. Budget, integrity and authorization holds propagate to the supervisor."""
        self.check()
        now = self.now()
        job = self.db.execute("SELECT id,attempts FROM jobs WHERE due<=? ORDER BY due,rowid LIMIT 1",(now,)).fetchone()
        if not job:
            return "idle"
        key,attempts = job
        try:
            outcome = synchronize(self.sdk,self.sdk.binding,key)
            if after and outcome in ("advanced","duplicate"):
                after(key)
        except (api.ServiceUnavailable,api.DeadlineExceeded,api.Aborted,TimeoutError):
            if attempts >= 6:
                raise
            with self.db:
                self.db.execute("UPDATE jobs SET attempts=attempts+1,due=? WHERE id=?",
                                (now+min(30,2**attempts),key))
            return "retry"
        # A crash between remote commit and local removal replays the same immutable key.
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE id=?",(key,))
        return outcome

    def close(self):
        self.db.close()
