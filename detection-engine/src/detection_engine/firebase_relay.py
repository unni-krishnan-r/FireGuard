"""Realtime Database transports FG3 bytes. Only the owner thread touches the gate."""
import json
from queue import Empty, Full, Queue
import re
from threading import Event as Stop, Thread
import time
from urllib.parse import urlsplit

import requests

from .contract import Event, Kind
from .proof import DEADLINE, Proof, decode_frame
from .runtime import Input

AUTH = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"


def session():
    client = requests.Session()
    client.trust_env = False
    return client


class Denied(Exception):
    pass


class Relay:
    def __init__(self, binding, api_key, email, password):
        if (not binding.relay or not re.fullmatch(r"AIza[\w-]{35}", api_key)
                or not email or not password):
            raise ValueError("missing relay configuration")
        self.room, = binding.rooms
        self.base = f"https://{binding.relay}/fg3/{binding.acquisition_id}/{self.room}/"
        self.credentials = (api_key, email, password)
        self.stop = Stop()
        self.events = Queue(8)
        self.outgoing = Queue(1)
        self.fatal = Stop()
        self.failed = Stop()
        self.threads = []

    def login(self, http):
        key, email, password = self.credentials
        with http.post(AUTH, params={"key": key}, timeout=(4, 6), allow_redirects=False,
                       json=dict(email=email, password=password, returnSecureToken=True)) as r:
            if r.status_code in (400, 401, 403):
                raise Denied
            if r.status_code != 200:
                raise OSError
            return r.json()["idToken"]

    def listen(self, http, token):
        url = self.base+"up.json"
        params = {"auth": token}
        for _ in range(4):
            with http.get(url, params=params, stream=True, headers={"Accept": "text/event-stream"},
                          timeout=(4, 55), allow_redirects=False) as response:
                if response.status_code == 307:
                    url = response.headers["Location"]
                    location = urlsplit(url)
                    if (location.scheme != "https" or location.username or location.port or
                            not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(firebaseio\.com|firebasedatabase\.app)",
                                             location.hostname or "")):
                        raise Denied
                    params = None
                    continue
                if response.status_code in (401, 403):
                    raise Denied
                if response.status_code != 200:
                    raise OSError
                self.events.put_nowait(("connected", None, time.monotonic()))
                initial = True
                kind = None
                until = time.monotonic()+3000
                for line in response.iter_lines(chunk_size=1):
                    if self.stop.is_set() or self.failed.is_set() or time.monotonic() >= until:
                        return
                    if line.startswith(b"event:"):
                        kind = line[6:].strip()
                        if kind == b"cancel":
                            raise Denied
                        if kind == b"auth_revoked":
                            return
                    elif line.startswith(b"data:") and kind == b"put":
                        if len(line) > 512:
                            raise Denied
                        obj = json.loads(line[5:])
                        # A reconnect snapshot may be an old sample or a proof from a prior session.
                        if initial:
                            initial = False
                            continue
                        value = obj["data"]
                        if (obj["path"] != "/" or not isinstance(value, str)
                                or not re.fullmatch(r"DATA3,(?:46473344[0-9a-f]{160}|46473350[0-9a-f]{128})", value)):
                            raise Denied
                        self.events.put_nowait(("frame", value, time.monotonic()))
                return
        raise Denied

    def reader(self):
        delay = 1
        with session() as http:
            while not self.stop.is_set():
                try:
                    self.failed.clear()
                    token = self.login(http)
                    self.token = token
                    self.listen(http, token)
                    delay = 1
                except Denied:
                    self.fatal.set()
                    return
                except (requests.RequestException, OSError, ValueError, KeyError, Full):
                    pass
                finally:
                    self.failed.set()
                self.stop.wait(delay)
                delay = min(delay*2, 30)

    def writer(self):
        with session() as http:
            while not self.stop.is_set():
                try:
                    wire, expires, token = self.outgoing.get(timeout=.2)
                except Empty:
                    continue
                if time.monotonic() >= expires or self.failed.is_set():
                    continue
                try:
                    with http.put(self.base+"ask.json", json=wire, timeout=(.5, .5),
                                  params={"auth": token, "print": "silent"}, allow_redirects=False) as r:
                        if r.status_code in (401, 403):
                            self.fatal.set()
                            return
                        if r.status_code not in (200, 204):
                            self.failed.set()
                except requests.RequestException:
                    self.failed.set()

    def start(self):
        for worker in (self.reader, self.writer):
            thread = Thread(target=worker, daemon=True)
            self.threads.append(thread)
            thread.start()

    def close(self):
        self.stop.set()
        for thread in self.threads:
            thread.join(.3)


def relay_inputs(rt, origin, relay):
    """Each challenge is sent only after consume() has checked the pending generation."""
    source = rt.cfg.binding.source
    room = relay.room
    start = time.monotonic()
    linked = False

    def now():
        return origin + time.monotonic() - start

    rt.gateway_link = "Waiting for Firebase relay"
    relay.start()
    try:
        while True:
            if relay.fatal.is_set() or not all(t.is_alive() for t in relay.threads):
                raise RuntimeError("relay authorization or protocol hold")
            try:
                kind, raw, arrived = relay.events.get(timeout=.1)
            except Empty:
                kind = None
            if relay.failed.is_set():
                if linked:
                    linked = False
                    rt.gateway_link = "Firebase relay disconnected"
                    yield Input(source, now(), Event(Kind.DISCONNECT))
            elif kind == "connected":
                linked = True
                rt.gateway_link = "Firebase relay connected"
            elif linked and kind == "frame" and time.monotonic()-arrived < .25:
                if len(raw) == 142:
                    # Old responses can legitimately arrive after a timeout. Authenticate
                    # before dropping them. The gate checks the active nonce and sample tag.
                    proof = decode_frame(raw, source, rt.gate.keys)
                    pending = rt.gate.pending.get(room)
                    if not isinstance(proof, Proof):
                        raise ValueError("unexpected response")
                    if not pending or now()-pending.started > DEADLINE:
                        yield Input(source, now(), silent_room=room)
                        continue
                yield Input(source, now(), Event(Kind.DIAGNOSTIC, "FG3"), raw=raw)
                for request in rt.requests():
                    deadline = start + rt.gate.pending[room].started - origin + DEADLINE
                    try:
                        relay.outgoing.put_nowait((request.decode("ascii").rstrip("\n"), deadline, relay.token))
                    except Full:
                        relay.failed.set()
            yield Input(source, now(), silent_room=room)
    finally:
        relay.close()
