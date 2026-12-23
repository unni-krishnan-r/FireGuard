"""Loopback-only viewer for a trusted operator on the acquisition workstation."""
from collections import deque
from contextlib import contextmanager
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import time

from .delivery import encode, fingerprint
from .fg3_receipts import LocalViewerRuntime
from .runtime_status import snapshot


class Projection:
    """Only the receiver thread reads committed events. The HTTP side sees bytes."""
    def __init__(self, rt):
        if type(rt) is not LocalViewerRuntime:
            raise ValueError("local receiver required")
        self.rt = rt
        binding = rt.cfg.binding
        self.session = dict(binding=binding.public(), rooms=binding.rooms, fg3=True,
                            session="Local gateway", site=binding.site,
                            stream=fingerprint(encode([binding.source.name, False]))[:16])
        self.samples = {room: deque(maxlen=60) for room in binding.rooms}
        self.states = {}
        self.incidents = deque(maxlen=60)
        self.position = self.due = 0
        self.update()

    def update(self):
        if time.monotonic() < self.due or self.rt.gate.pending:
            return
        store = self.rt.store
        for pos, key, body, checksum, seal in store.db.execute(
                "SELECT position,id,body,checksum,fg3_seal FROM pending WHERE position>? ORDER BY position",
                (self.position,)):
            store._verify_event(body, seal)
            event = json.loads(body)
            if event["idempotency_key"] != key or fingerprint(body) != checksum:
                raise ValueError("invalid stored receipt")
            room = event["room"]
            row = (key, dict(body=body, checksum=checksum))
            if event["kind"] == "telemetry":
                self.samples[room].append(row)
            else:
                self.states[room] = row
                if event["kind"] == "incident":
                    self.incidents.append(row)
            self.position = pos
        rows = dict(self.incidents)
        rows.update(self.states.values())
        for samples in self.samples.values():
            rows.update(samples)
        self.data = encode(dict(session=self.session, report=snapshot(self.rt, time.time()),
                                gateway=getattr(self.rt, "gateway_link", None),
                                receipts=rows)).encode()
        self.due = time.monotonic() + .5


@contextmanager
def dashboard(rt, directory, password, port=8765):
    """One run, one operator secret. No directory browsing, cookies, CORS or request logs."""
    if not 16 <= len(password) <= 128 or not password.isascii() or not password.isprintable() or password.strip() != password:
        raise ValueError("use a private 16-128 character ASCII passphrase")
    assets = {"/?mode=local": ("text/html; charset=utf-8", (directory/"index.html").read_bytes())}
    types = {".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".woff2": "font/woff2"}
    for path in [directory/"favicon.png", *(directory/"assets").glob("*")]:
        if path.is_file() and path.suffix in types and path.resolve().is_relative_to(directory.resolve()):
            assets["/"+path.relative_to(directory).as_posix()] = types[path.suffix], path.read_bytes()
    view = Projection(rt)

    class Reader(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if (self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}" or
                    self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")):
                return self.send_error(403)
            if self.path == "/api/fg3":
                auth = self.headers.get("Authorization", "")
                if not auth.isascii() or not hmac.compare_digest(auth, "Bearer " + password):
                    return self.send_error(401)
                mime, content = "application/json", view.data
            elif self.path in assets:
                mime, content = assets[self.path]
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", port), Reader) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, view.update
        finally:
            server.shutdown()
            thread.join()
