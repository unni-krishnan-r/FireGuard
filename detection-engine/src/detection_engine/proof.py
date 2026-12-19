"""FG3 authenticated frames and one outstanding post-receipt challenge per node."""
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
import hmac
import json
import math
import re
import secrets
import struct

from .contract import ROOM, Event, Source, Values, validate

DATA = struct.Struct("<4s16sIffiiIQ16s")
CONTROL = struct.Struct("<4s16s16s16s")
TAG = 16
DEADLINE = 1.0
HEX = re.compile(r"[0-9a-f]+")


def mac(key: bytes, body: bytes) -> bytes:
    return hmac.digest(key, body, "sha256")[:TAG]


def load_keys(path, binding):
    """Local per-registration mapping. Never serialize or log the secret material."""
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    try:
        document = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if (type(document) is not dict or set(document) != {"acquisition_id", "nodes"}
                or document["acquisition_id"] != binding.acquisition_id):
            raise ValueError
        nodes = document["nodes"]
        if type(nodes) is not dict or set(nodes) != {node for _, node in binding.nodes}:
            raise ValueError
        keys = {}
        for room, node in binding.nodes:
            value = nodes[node]
            if not isinstance(value, str) or len(value) != 64 or not HEX.fullmatch(value):
                raise ValueError
            keys[room] = bytes.fromhex(value)
        return keys
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        raise ValueError("invalid FG3 enrollment") from None


@dataclass(frozen=True)
class Cursor:
    generation: int
    boot: bytes
    seq: int
    tag: bytes


@dataclass(frozen=True)
class Observation:
    event: Event
    cursor: Cursor
    raw: bytes
    authentic: bool

    @property
    def room(self):
        return self.event.reading.room


@dataclass(frozen=True)
class Proof:
    room: str
    tag: bytes
    nonce: bytes


@dataclass
class Pending:
    sample: Observation
    nonce: bytes
    started: float


@dataclass(frozen=True)
class Verdict:
    kind: str
    sample: Observation | None = None
    request: bytes | None = None


def decode_frame(line: str, source: Source, keys: dict[str, bytes]):
    if not line.startswith("DATA3,") or len(line) not in (174, 142) or not HEX.fullmatch(line[6:]):
        raise ValueError("FG3 encoding")
    raw = bytes.fromhex(line[6:])
    body, tag = raw[:-TAG], raw[-TAG:]
    name = body[4:20]
    room = name.rstrip(b"\0").decode("ascii")
    if room not in keys or name != room.encode().ljust(16, b"\0"):
        raise ValueError("FG3 assignment")
    authentic = hmac.compare_digest(mac(keys[room], body), tag)
    if len(body) == CONTROL.size:
        magic, _, reference, nonce = CONTROL.unpack(body)
        if magic != b"FG3P" or not authentic:
            raise ValueError("FG3 proof")
        return Proof(room, reference, nonce)
    magic, _, seq, temp, hum, gas, flame, uptime, generation, boot = DATA.unpack(body)
    # Validate the original float domain before applying the legacy one-decimal
    # precision. Rounding must never turn an out-of-range channel into valid input.
    values = Values(room, seq, float(f"{temp:.1f}") if -40 <= temp <= 80 else temp,
                    float(f"{hum:.1f}") if 0 <= hum <= 100 else hum, gas, flame)
    event = validate(values, source, datetime.now(UTC))
    reading = replace(event.reading, boot_id=boot.hex(), uptime_ms=uptime)
    valid = (magic in (b"FG3D", b"FG3U") and (magic == b"FG3D") == bool(generation)
             and seq > 0 and any(boot))
    return Observation(replace(event, reading=reading), Cursor(generation, boot, seq, tag),
                       raw, authentic and valid)


def order(head: Cursor | None, new: Cursor) -> str:
    if not new.generation:
        return "storage_fault"
    if head is None:
        return "advance"
    if new.generation < head.generation:
        return "retired"
    if new.generation > head.generation:
        return "advance" if new.boot != head.boot else "conflict"
    if new.boot != head.boot:
        return "conflict"
    if new.seq < head.seq:
        return "historical"
    if new.seq == head.seq:
        return "duplicate" if new.tag == head.tag else "conflict"
    return "advance"


@dataclass
class Gate:
    keys: dict[str, bytes] = field(repr=False)
    heads: dict[str, Cursor] = field(default_factory=dict)
    session: int = 0
    counter: int = field(default=0, init=False)
    pending: dict[str, Pending] = field(default_factory=dict, init=False)

    def __post_init__(self):
        self.keys = dict(self.keys)
        if (not 1 <= len(self.keys) <= 3 or any(not ROOM.fullmatch(room) or len(room) > 15
                or type(key) is not bytes or len(key) != 32 or not any(key)
                for room, key in self.keys.items()) or len(set(self.keys.values())) != len(self.keys)):
            raise ValueError("invalid or repeated FG3 key")

    def expire(self, room, at):
        wait = self.pending.get(room)
        if wait and not 0 <= at - wait.started <= DEADLINE:
            del self.pending[room]
            return True
        return False

    def receive(self, frame: Observation | Proof, at: float) -> Verdict:
        if not math.isfinite(at) or at < 0:
            raise ValueError("invalid FG3 clock")
        room = frame.room
        expired = self.expire(room, at)
        wait = self.pending.get(room)
        if isinstance(frame, Proof):
            if not wait or frame.tag != wait.sample.cursor.tag or frame.nonce != wait.nonce:
                return Verdict("expired" if expired else "unmatched_proof")
            del self.pending[room]
            sample = wait.sample
            outcome = order(self.heads.get(room), sample.cursor)
            if outcome != "advance":
                return Verdict(outcome, sample)
            # One owner. A failed persistence transaction is fatal to this instance.
            self.heads[room] = sample.cursor
            return Verdict("verified", sample)
        if not frame.authentic:
            return Verdict("untrusted", frame)
        if not frame.cursor.generation:
            self.pending.pop(room, None)
            return Verdict("storage_fault", frame)
        outcome = order(self.heads.get(room), frame.cursor)
        if outcome != "advance":
            if outcome == "conflict":
                self.pending.pop(room, None)
            return Verdict(outcome, frame)
        if wait:
            relative = order(wait.sample.cursor, frame.cursor)
            if relative == "conflict":
                del self.pending[room]
                return Verdict("conflict", frame)
            if relative == "duplicate":
                return Verdict("pending_duplicate", frame)
            if relative != "advance":
                return Verdict("superseded", frame)
        # Domain separation and durable owner epoch also cover a repeated RNG draw.
        if self.counter >= (1 << 64) - 1:
            raise OverflowError("FG3 challenge space exhausted")
        self.counter += 1
        nonce = mac(self.keys[room], b"FG3 challenge v1" +
                    struct.pack("<QQ", self.session, self.counter) +
                    frame.cursor.tag + secrets.token_bytes(16))
        self.pending[room] = Pending(frame, nonce, at)
        body = CONTROL.pack(b"FG3Q", room.encode("ascii"), frame.cursor.tag, nonce)
        request = b"ASK3," + (body + mac(self.keys[room], body)).hex().encode("ascii") + b"\n"
        return Verdict("pending", frame, request)
