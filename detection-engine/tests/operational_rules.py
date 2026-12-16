"""Exercise candidate physical policy with dummy identities in loopback emulators."""
from contextlib import closing
import json
import secrets
import subprocess

from firebase_admin import auth
from detection_engine.contract import Source
from detection_engine.firestore_emulator import FirestoreEmulator, require_emulators


def main():
    require_emulators()
    with closing(FirestoreEmulator(Source("mock-serial:rules", True))) as sdk:
        password = secrets.token_urlsafe(24)
        for name in ("reader", "unverified", "unassigned"):
            user = auth.create_user(email=name+"@example.invalid", email_verified=name!="unverified",
                                    password=password, app=sdk.app)
            if name != "unassigned":
                auth.set_custom_user_claims(user.uid, {
                    "fireguard_reader": True, "fireguard_stream": "fixture", "fireguard_session": "test"
                }, app=sdk.app)
        subprocess.run(["node", "detection-engine/tests/operational_rules.mjs"], check=True,
                       input=json.dumps(password), text=True, timeout=25)


if __name__ == "__main__":
    main()
