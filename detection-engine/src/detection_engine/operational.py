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
from .quota import WriteBudget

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
        self.validate()
        if runtime.cfg.binding != self.binding or runtime.publisher or runtime.delivery:
            raise ValueError("fresh worker and matching checkpoint required")
        worker = runtime.start_delivery(self.event_writer, budget=attempts, rate=rate)
        return worker, runtime.start_status(commission=self)


def _credentials(plan, principal):
    # Only an interactive user's ADC may mint short-lived, purpose-specific credentials.
    from google.oauth2.credentials import Credentials as UserADC
    user, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    if (type(user) is not UserADC or project != plan.project or
            user.universe_domain != "googleapis.com"):
        raise ValueError("expected user ADC in the commissioned project")
    return Credentials(source_credentials=user, target_principal=principal,
                       target_scopes=["https://www.googleapis.com/auth/datastore"], lifetime=900)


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

    def charge(self, kind):
        if kind != "marker" and (kind == "status") != self.reporting:
            raise ValueError("wrong principal for operation")
        super().charge(kind)

    def close(self):
        self.client.close()
