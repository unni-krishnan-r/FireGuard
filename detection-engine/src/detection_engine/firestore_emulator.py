"""Shared Firestore receipt protocol and isolated demo transport."""
import os
from uuid import uuid4

import firebase_admin
from firebase_admin import firestore
from google.api_core import exceptions as api
from google.auth.credentials import AnonymousCredentials

from .quota import BudgetStop
from .contract import ROOM, Source
from .delivery import Ack, _pending, encode, fingerprint, source_notice

PROJECT = "demo-fireguard-local"
HOST = "127.0.0.1:8080"
AUTH = "127.0.0.1:9099"


def require_emulators():
    if (os.getenv("GCLOUD_PROJECT") != PROJECT
            or os.getenv("GOOGLE_CLOUD_PROJECT", PROJECT) != PROJECT
            or os.getenv("FIRESTORE_EMULATOR_HOST") != HOST
            or os.getenv("FIREBASE_AUTH_EMULATOR_HOST") != AUTH
            or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")):
        raise ValueError("isolated FireGuard emulator environment required")


class ReceiptWriter:
    """Adapter subclasses own SDK construction and destination checks."""

    def guard(self):
        raise NotImplementedError

    def charge(self, kind):
        self.guard()
        if self.budget is not None:
            self.budget.charge(kind)

    def ensure_binding(self):
        if not self.binding or self.verified:
            return
        ref = self.client.document(self.scope)
        marker = self.binding.public()
        remote = ref.get(timeout=self.timeout, retry=None)
        if not remote.exists:
            try:
                self.charge("marker")
                result = ref.create(marker, timeout=self.timeout, retry=None)
                if result is None or result.update_time is None:
                    raise ValueError("marker write unconfirmed")
            except api.Conflict:
                remote = ref.get(timeout=self.timeout, retry=None)
                if not remote.exists:
                    raise ValueError("missing remote binding")
        if remote.exists and remote.to_dict() != marker:
            raise ValueError("remote binding mismatch")
        self.verified = True

    def publish(self, status):
        self.guard()
        if not self.binding or status["binding"] != self.binding.public():
            raise ValueError("status outside bound session")
        self.ensure_binding()
        self.charge("status")
        result = self.client.document(self.scope + "/runtime/current").set(
            status, timeout=self.timeout, retry=None)
        if result is None or result.update_time is None:
            raise ValueError("status write unconfirmed")

    def send(self, envelope: dict) -> Ack:
        key = envelope["idempotency_key"]
        try:
            self.guard()
        except ValueError:
            self.status = "configuration"
            return Ack(key, False)
        try:
            room = envelope["room"]
            if (not ROOM.fullmatch(room) or len(room) > 15 or
                    envelope["notice"] != source_notice(self.source)):
                raise ValueError("unexpected room or source")
            body = encode(envelope)
            checksum = fingerprint(body)
            sources = {(self.stream, room): [self.source.name, self.source.synthetic, room]}
            _pending((key, body, checksum, 0, 0, 0), sources, envelope["config"])
        except (ValueError, TypeError, KeyError):
            self.status = "configuration"
            return Ack(key, False)

        doc = self.client.document(f"{self.scope}/events/{key}")
        receipt = {"body": body, "checksum": checksum}
        try:
            if self.binding:
                if room not in self.binding.rooms:
                    raise ValueError("room outside bound session")
                self.ensure_binding()
                field = "sample_room" if envelope["kind"] == "telemetry" else "state_room"
                receipt.update({field: room, "at": envelope["at_s"],
                                "acquisition_id": self.binding.acquisition_id})
                if envelope["kind"] == "incident":
                    receipt["incident"] = True
            try:
                self.charge(envelope["kind"])
                result = doc.create(receipt, timeout=self.timeout, retry=None)
            except api.Aborted:
                raise
            except api.Conflict:
                snapshot = doc.get(timeout=self.timeout, retry=None)
                if not snapshot.exists:
                    self.status = "service"
                    return Ack(key, False)
                if snapshot.to_dict() != receipt:
                    self.status = "conflict"
                    return Ack(key, False, retryable=False)
                self.status = "duplicate"
                return Ack(key, True)
            if result is None or result.update_time is None:
                self.status = "service"
                return Ack(key, False)
            self.status = "created"
            return Ack(key, True)
        except BudgetStop as exc:
            self.status = str(exc)
        except ValueError:
            self.status = "configuration"
        except (api.GatewayTimeout, TimeoutError):
            self.status = "deadline"
        except (api.ServiceUnavailable, OSError):
            self.status = "unavailable"
        except api.TooManyRequests:
            self.status = "quota"
        except (api.Forbidden, api.Unauthorized):
            self.status = "permission"
        except api.GoogleAPICallError:
            self.status = "service"
        return Ack(key, False)


class FirestoreEmulator(ReceiptWriter):
    """One SDK client per sender worker. No default app or credential discovery."""
    def __init__(self, source: Source, *, timeout=2.0, binding=None, budget=None):
        require_emulators()
        if type(timeout) not in (int, float) or not 0 < timeout <= 2:
            raise ValueError("invalid RPC deadline")
        if source.name.startswith("session-replay:"):
            lane = "replay"
        elif source.synthetic is True and source.name.startswith(("mock-serial:", "synthetic:")):
            lane = "synthetic"
        else:
            raise ValueError("unsupported source")
        self.budget = budget
        if budget and budget.project != PROJECT:
            raise ValueError("wrong budget project")
        self.source = source
        self.stream = fingerprint(encode([source.name, source.synthetic]))[:16]
        self.scope = f"environments/{lane}/streams/{self.stream}"
        self.binding = binding
        self.verified = False
        if binding:
            if lane != "synthetic" or binding.source != source:
                raise ValueError("unapproved session destination")
            self.scope += "/sessions/" + binding.demo_id
        self.timeout = timeout
        self.status = "ready"
        self.app = firebase_admin.initialize_app(
            AnonymousCredentials(), {"projectId": PROJECT}, name="offline-" + uuid4().hex)
        try:
            self.client = firestore.client(self.app)
            # Check the endpoint actually captured by the pinned SDK before the first RPC.
            if getattr(self.client, "_emulator_host", None) != HOST or self.client.project != PROJECT:
                raise ValueError("unexpected Firestore endpoint")
        except BaseException:
            firebase_admin.delete_app(self.app)
            raise

    def close(self):
        try:
            self.client.close()
        finally:
            firebase_admin.delete_app(self.app)

    def guard(self):
        require_emulators()
