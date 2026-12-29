"""Commissioned Firestore only. Importing this module never discovers credentials."""
from dataclasses import dataclass
import os
import re

import google.auth
from google.auth.impersonated_credentials import Credentials
from google.cloud import firestore, firestore_admin_v1
from google.cloud.firestore_admin_v1.types import Database

from .binding import Binding
from .delivery import encode, fingerprint
from .firestore_emulator import ReceiptWriter
from .quota import DEFAULT, WriteBudget
from .runtime_status import SCHEMA, TTL

ENDPOINT = "firestore.googleapis.com"


@dataclass(frozen=True)
class Commission:
    binding: Binding
    project: str
    location: str
    sender: str
    reporter: str
    budget: WriteBudget
    enabled: bool = False

    def validate(self):
        binding = self.binding
        if (self.enabled is not True or binding.environment != "operational"
                or binding.destination != f"{self.project}/{self.location}"
                or not isinstance(self.budget, WriteBudget) or self.budget.project != self.project
                or self.budget.limit > DEFAULT
                or self.sender == self.reporter
                or any(not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]@" +
                                        re.escape(self.project) + r"\.iam\.gserviceaccount\.com", email)
                       for email in (self.sender, self.reporter))):
            raise ValueError("live commissioning disabled or inconsistent")
        if (os.getenv("FIREGUARD_COMMISSION") != binding.destination + "/" + binding.demo_id
                or os.getenv("GOOGLE_CLOUD_PROJECT") != self.project
                or os.getenv("GCLOUD_PROJECT", self.project) != self.project
                or any(os.getenv(key) for key in (
                    "FIRESTORE_EMULATOR_HOST", "FIREBASE_AUTH_EMULATOR_HOST", "FIREBASE_EMULATOR_HUB",
                    "FIREBASE_DATABASE_EMULATOR_HOST",
                    "FIREBASE_CONFIG", "GOOGLE_APPLICATION_CREDENTIALS", "FIREBASE_TOKEN",
                    "DATASTORE_EMULATOR_HOST", "GOOGLE_CLOUD_UNIVERSE_DOMAIN"))):
            raise ValueError("explicit isolated operational environment required")

    def event_writer(self):
        return OperationalFirestore(self, status=False)

    def status_writer(self, binding):
        if self.binding != binding:
            raise ValueError("status binding mismatch")
        return OperationalFirestore(self, status=True)

    def start(self, runtime, *, attempts=18000, rate=3):
        from .fg3_receipts import CommissionedRuntime
        self.validate()
        if runtime.cfg.binding != self.binding or runtime.publisher or runtime.delivery:
            raise ValueError("fresh worker and matching checkpoint required")
        if isinstance(runtime, CommissionedRuntime):
            return runtime.start_commissioned(self, attempts=attempts, rate=rate)
        if self.binding.relay:
            raise ValueError("relay requires the commissioned FG3 gate")
        worker = runtime.start_delivery(self.event_writer, budget=attempts, rate=rate)
        return worker, runtime.start_status(commission=self)


def _credentials(plan, principal, *, push=False):
    # Only an interactive user's ADC may mint short-lived, purpose-specific credentials.
    plan.validate()
    if principal not in (plan.sender, plan.reporter):
        raise ValueError("unregistered impersonation target")
    from google.oauth2.credentials import Credentials as UserADC
    user, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    if (type(user) is not UserADC or project != plan.project or
            user.universe_domain != "googleapis.com"):
        raise ValueError("expected user ADC in the commissioned project")
    scopes = ["https://www.googleapis.com/auth/datastore"]
    if push:
        if principal != plan.sender:
            raise ValueError("reporter cannot dispatch")
        scopes = ["https://www.googleapis.com/auth/firebase.messaging",
                  "https://www.googleapis.com/auth/identitytoolkit"]
    return Credentials(source_credentials=user, target_principal=principal,
                       target_scopes=scopes, lifetime=900)


def _check_database(plan, metadata):
    if (metadata.name != f"projects/{plan.project}/databases/(default)"
            or metadata.location_id != plan.location
            or metadata.type_ != Database.DatabaseType.FIRESTORE_NATIVE
            or metadata.database_edition != Database.DatabaseEdition.STANDARD):
        raise ValueError("unexpected project, database, location, mode or edition")


class OperationalFirestore(ReceiptWriter):
    requires_worker = True

    def __init__(self, plan, *, status):
        plan.validate()
        if type(status) is not bool:
            raise ValueError("explicit writer role required")
        self.plan = plan
        self.budget = plan.budget
        self.reporting = status
        self.binding = plan.binding
        self.source = plan.binding.source
        self.stream = fingerprint(encode([self.source.name, False]))[:16]
        self.scope = f"environments/operational/streams/{self.stream}/sessions/{self.binding.demo_id}"
        self.timeout = 2.
        self.status = "ready"
        self.verified = False
        credentials = _credentials(plan, plan.reporter if status else plan.sender)
        options = {"api_endpoint": ENDPOINT}
        with firestore_admin_v1.FirestoreAdminClient(credentials=credentials,
                                                     client_options=options) as admin:
            metadata = admin.get_database(name=f"projects/{plan.project}/databases/(default)",
                                          timeout=self.timeout, retry=None)
            _check_database(plan, metadata)
        plan.validate()
        self.client = firestore.Client(project=plan.project, database="(default)",
                                       credentials=credentials, client_options=options)
        if self.client.project != plan.project or getattr(self.client, "_emulator_host", None):
            self.client.close()
            raise ValueError("unexpected Firestore target")

    def guard(self):
        self.plan.validate()

    def ensure_binding(self):
        self.guard()
        super().ensure_binding()

    def send(self, envelope):
        if self.reporting:
            raise ValueError("reporter cannot send events")
        return super().send(envelope)

    def publish(self, status):
        labels = ("acquisition", "detection", "storage", "sync")
        counts = ("pending", "deferred", "dead")
        fields = {"schema", "binding", "updated_ms", "expires_ms", *labels, *counts}
        if type(status) is dict and "fg3" in status:
            fields.add("fg3")
            rooms = status["fg3"]
            if (type(rooms) is not dict or set(rooms) != set(self.binding.rooms) or
                    any(type(v) is not dict or set(v) != {"coverage", "review"} or type(v["review"]) is not bool
                        or v["coverage"] not in ("verified", "unverified", "awaiting_proof", "proof_expired",
                            "unavailable", "disconnected", "legacy_unverified", "clock_fault",
                            "untrusted", "storage_fault", "conflict") for v in rooms.values())):
                raise ValueError("invalid FG3 coverage")
        if (not self.reporting or type(status) is not dict or
                set(status) != fields or
                status["schema"] != SCHEMA or type(status["updated_ms"]) is not int or
                type(status["expires_ms"]) is not int or status["updated_ms"] < 0 or
                status["expires_ms"] != status["updated_ms"] + TTL*1000 or
                status["expires_ms"] > 2**53-1 or
                any(status[k] not in ("unknown", "healthy", "disconnected", "unavailable", "degraded")
                    for k in labels) or
                any(status[k] is not None and (type(status[k]) is not int or
                    not 0 <= status[k] <= 2**53-1) for k in counts)):
            raise ValueError("invalid reporter operation")
        super().publish(status)

    def charge(self, kind):
        if kind != "marker" and (kind == "status") != self.reporting:
            raise ValueError("wrong principal for operation")
        super().charge(kind)

    def close(self):
        self.client.close()
