"""Shared restart state machine. Trial remains confined to synthetic runtimes."""
from contextlib import closing
from hashlib import sha256
import hmac
import json
from math import isfinite
import secrets
import sqlite3
import struct
from google.api_core import exceptions as api

from .contract import Event, Kind
from .delivery import encode
from .fg3_emulator import FG3EmulatorRuntime
from .firestore_emulator import FirestoreEmulator
from .proof import CONTROL, DEADLINE, TAG, Observation, decode_frame, mac
from .runtime import Input

OFFER = struct.Struct("<4s16sQQ16s16s")
MAX = 2**64-1


def require(condition):
    if not condition:
        raise ValueError("boot trial hold")


def identity(cursor):
    return [cursor.generation, cursor.boot.hex(), cursor.seq, cursor.tag.hex()]


class _Anchor:
    def enroll(self, seal):
        self.sdk.guard()
        self.sdk.charge("marker")
        self.ref.create({"commitment": seal.hex()}, retry=None, timeout=2)

    def check(self, seal):
        self.sdk.guard()
        try:
            snap = self.ref.get(retry=None, timeout=2)
        except (api.ServiceUnavailable,api.DeadlineExceeded,TimeoutError) as exc:
            raise WitnessReadUnavailable from exc
        require(snap.exists and snap.to_dict() == {"commitment": seal.hex()})
        return snap.update_time

    def advance(self, version, seal):
        self.sdk.guard()
        option = self.sdk.client.write_option(last_update_time=version)
        self.sdk.charge("other")
        self.ref.update({"commitment": seal.hex()}, option=option, retry=None, timeout=2)


class WitnessReadUnavailable(Exception):
    """Read failed before dispatch. Never raised for an uncertain write."""


class EmulatorAnchor(_Anchor):
    def __init__(self, sdk):
        require(type(sdk) is FirestoreEmulator and sdk.binding and sdk.binding.source.synthetic)
        sdk.guard()
        self.sdk = sdk
        self.ref = sdk.client.document("environments/synthetic/bootWitness/" + sdk.binding.acquisition_id)


class _Witness:
    ceiling = MAX

    def __init__(self, runtime, path, anchor):
        self.rt = runtime
        self.binding = runtime.cfg.binding
        self.room, = self.binding.rooms
        self.key = runtime.gate.keys[self.room]
        self.context = sha256(encode(self.binding.public()).encode()).digest()[:TAG]
        self.path = path
        self.anchor = anchor
        self.head()

    def head(self):
        self.rt._ready()
        require(self.room in self.rt.gate.heads)
        cursor = self.rt.gate.heads[self.room]
        row = self.rt.store.db.execute("SELECT frame FROM verified WHERE room=?", (self.room,)).fetchone()
        require(row and row[0] and not self.rt.store.db.in_transaction)
        observed = decode_frame("DATA3,"+row[0], self.binding.source, self.rt.gate.keys)
        require(isinstance(observed, Observation) and observed.authentic and observed.cursor == cursor)
        return identity(cursor)

    def seal(self, text):
        # A mirrored ledger cannot be reopened as a standalone fixture during an outage.
        mode = b"mirrored" if self.anchor else b"local"
        return mac(self.key, b"FG4 trial witness v1\0"+mode+self.context+text.encode())

    def _provision(self):
        # Never recreate on missing state during message processing.
        head = self.head()
        self.path.touch(exist_ok=False)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE witness(id INTEGER PRIMARY KEY CHECK(id=1),body TEXT,seal BLOB)")
            text = encode(dict(head=head, phase="steady", boots=[head[1]], ticket=None))
            db.execute("INSERT INTO witness VALUES(1,?,?)", (text, self.seal(text)))
            if self.anchor:
                self.anchor.enroll(self.seal(text))

    def receive(self, line, at):
        require(self.path.is_file() and not self.path.is_symlink())
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=rw", uri=True)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE")
            text, seal = db.execute("SELECT body,seal FROM witness WHERE id=1").fetchone()
            require(hmac.compare_digest(seal, self.seal(text)))
            if self.anchor:
                version = self.anchor.check(seal)
            state = json.loads(text)
            require(self.head() == state["head"])
            result = self.dispatch(state, line, at)
            changed = encode(state)
            if changed != text:
                db.execute("UPDATE witness SET body=?,seal=? WHERE id=1", (changed,self.seal(changed)))
                if self.anchor:
                    # No blind write or retry. An uncertain outcome fences this receiver.
                    self.anchor.advance(version, self.seal(changed))
            # The context manager commits before a ticket can leave this function.
            return result

    def dispatch(self, state, line, at):
        require(isinstance(line,str) and line.startswith("DATA3,") and len(line) in (142,174))
        require(isfinite(at) and at >= self.rt.monitor.rooms[self.binding.source, self.room].clock)
        generation, previous_boot, _, _ = state["head"]
        phase = state["phase"]
        if line.startswith("DATA3,464734"):
            require(len(line)==174 and not self.rt.outgoing
                    and not self.rt.store.unresolved(self.room))
            raw = bytes.fromhex(line[6:])
            body, tag = raw[:-TAG], raw[-TAG:]
            require(len(body)==OFFER.size and hmac.compare_digest(mac(self.key,body),tag))
            magic, name, floor, inverse, field, boot = OFFER.unpack(body)
            require(name == self.room.encode().ljust(16,b"\0") and floor ^ inverse == MAX and any(boot))
            if magic == b"FG4H":
                require(field == self.context and floor == generation < self.ceiling and phase in ("steady","armed"))
                if phase == "steady":
                    require(boot.hex() not in state["boots"])
                    state["phase"] = "armed"
                    state["ticket"] = secrets.token_hex(TAG)
                    state["boots"].append(boot.hex())
                response = b"FG4A"
            else:
                require(magic == b"FG4R" and floor == generation+1 and phase in ("armed","readback")
                        and field.hex() == state["ticket"])
                state["phase"] = "readback"
                response = b"FG4C"
            require(boot.hex() == state["boots"][-1] and boot.hex() != previous_boot)
            # A reboot can strand an ordinary sample challenge. Only a fully
            # authenticated offer may drive the existing silence/expiry path.
            pending = self.rt.gate.pending.get(self.room)
            if pending:
                require(at - pending.started > DEADLINE)
                self.rt.process(Input(self.binding.source, at, silent_room=self.room))
                require(not self.rt.gate.pending and not self.rt.store.unresolved(self.room))
            control = CONTROL.pack(response, name, tag, bytes.fromhex(state["ticket"]))
            return "ASK3,"+(control+mac(self.key,control)).hex()

        # A signed successor is still only a candidate. The normal FG3 gate
        # must authenticate a fresh live proof and commit its cursor first.
        require(phase in ("steady","readback"))
        frame = decode_frame(line, self.binding.source, self.rt.gate.keys)
        if isinstance(frame, Observation):
            require(frame.authentic)
            cursor = frame.cursor
        else:
            wait = self.rt.gate.pending.get(self.room)
            require(wait)
            cursor = wait.sample.cursor
        require(cursor.generation == generation+(phase == "readback")
                and cursor.boot.hex() == state["boots"][-1])
        self.rt.process(Input(self.binding.source,at,Event(Kind.DIAGNOSTIC,"FG3"),raw=line))
        if self.rt.confirmed:
            require(self.head() == identity(cursor))
            state.update(head=self.head(),phase="steady",ticket=None)
        messages = self.rt.requests()
        return messages[0].decode().strip() if messages else None


class Trial(_Witness):
    def __init__(self,runtime,path,anchor=None):
        require(type(runtime) is FG3EmulatorRuntime and runtime.cfg.binding.source.synthetic)
        require(anchor is None or (type(anchor) is EmulatorAnchor and anchor.sdk.binding == runtime.cfg.binding))
        super().__init__(runtime,path,anchor)

    def provision_fixture(self):
        self._provision()
