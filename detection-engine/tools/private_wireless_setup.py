"""Owner-operated Auth setup. Never accepts passwords as command-line arguments."""
from getpass import getpass
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import webbrowser
from uuid import uuid4

import requests

PROJECT = "fireguard-2027"
PRIVATE = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"
ROLES = ("viewer", "gateway", "engine")


class Failure(Exception):
    pass


class ChangeAddress(Exception):
    pass


def status(message):
    # Only controlled labels and Firebase error identifiers, never HTTP bodies.
    (PRIVATE/"account-setup.status").write_text(message, encoding="ascii")
    print(message, flush=True)


def auth(http, key, action, **fields):
    try:
        r = http.post("https://identitytoolkit.googleapis.com/v1/accounts:"+action,
                      params={"key": key}, json=fields, timeout=20, allow_redirects=False)
        body = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise Failure(action+" "+type(exc).__name__) from None
    if r.status_code != 200:
        error = body.get("error", {})
        reasons = [d.get("reason", "") for d in error.get("details", []) if isinstance(d, dict)]
        reasons += [error.get("message", "").split(" ", 1)[0].rstrip(":"), error.get("status", "")]
        code = next((x for x in reasons if re.fullmatch(r"[A-Z][A-Z0-9_]{2,70}", x)), "UNKNOWN")
        raise Failure(f"{action} HTTP {r.status_code} {code}")
    return body


def account(http, key, role, saved, other):
    status(role+" - waiting for private login")
    if saved and role == "viewer":
        print("Saved Viewer email:", saved["email"])
        if input("Press Enter to keep this email or type CHANGE to use another inbox: ").strip().upper() == "CHANGE":
            path = PRIVATE/"account-viewer.json"
            if json.loads(path.read_bytes()) != saved:
                raise Failure("Account identity mismatch.")
            path.rename(PRIVATE/f"unused-viewer-{uuid4()}.json")
            raise ChangeAddress
    while True:
        email = saved["email"] if saved else getpass("Email address you control (hidden): ").strip()
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) and email.casefold() not in other:
            break
        if saved:
            raise Failure("Conflicting saved identity.")
        print("Address already used by another role." if email.casefold() in other else "Please enter a full email address.")
    create = False
    if not saved:
        choice = input("If you can open this inbox, press Enter to create or type EXISTING to sign in. Type CHANGE to re-enter the email: ").strip().upper()
        if choice == "CHANGE":
            raise ChangeAddress
        if choice not in ("", "EXISTING"):
            raise Failure("Please choose Enter, EXISTING or CHANGE.")
        create = not choice
    while True:
        generated = False
        if create:
            password = getpass("Choose a new password (12+ characters) or press Enter to generate one: ")
            if not password:
                password = "Fg9!"+secrets.token_urlsafe(18)
                generated = True
            elif len(password) < 12 or password != getpass("Confirm new password: "):
                print("Password too short or confirmation differed. Try again.")
                continue
        else:
            password = getpass("Existing Firebase password: ")
        try:
            result = auth(http, key, "signUp" if create else "signInWithPassword",
                          email=email, password=password, returnSecureToken=True)
        except Failure as exc:
            if create and str(exc).endswith(" EMAIL_EXISTS"):
                print("Account exists. Use its current password.")
                create = False
                continue
            raise
        if generated:
            # Show the generated secret only to the interactive owner, never to stdout or a log.
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,
                f"Save this {role} login in your password manager before closing.\n\nEmail: {email}\nPassword: {password}",
                "FireGuard private login", 0x40000)
        break
    info = auth(http, key, "lookup", idToken=result["idToken"])["users"][0]
    identity = dict(email=info["email"], uid=info["localId"])
    if saved and identity != saved:
        raise Failure("Account identity mismatch.")
    path = PRIVATE/("account-"+role+".json")
    if not path.exists():
        with path.open("x", encoding="utf8") as f:
            json.dump(identity, f)
    if not info.get("emailVerified"):
        if create or input("Press Enter to send a verification link or type SKIP if already sent: ").strip() == "":
            auth(http, key, "sendOobCode", requestType="VERIFY_EMAIL", idToken=result["idToken"])
        status(role+" - waiting for email verification")
        while not info.get("emailVerified"):
            if input("Open the verification link and press Enter, or type CHANGE for a different email: ").strip().upper() == "CHANGE":
                if json.loads(path.read_bytes()) != identity:
                    raise Failure("Account identity mismatch.")
                path.rename(PRIVATE/f"unused-{role}-{uuid4()}.json")
                raise ChangeAddress
            info = auth(http, key, "lookup", idToken=result["idToken"])["users"][0]
    return identity, password


def assign(role, identity, viewer, *, check_missing=None):
    import firebase_admin
    from firebase_admin import auth as admin, credentials
    from google.oauth2.credentials import Credentials
    if any(os.getenv(k) for k in ("FIREBASE_AUTH_EMULATOR_HOST", "FIREBASE_CONFIG")):
        raise Failure("Use an isolated production shell.")
    session = viewer["session"]
    binding = session["binding"]
    if (viewer["projectId"] != PROJECT or binding["environment"] != "operational"
            or binding["destination"] != PROJECT+"/asia-south1" or session["rooms"] != ["B1-F1-R101"]):
        raise Failure("Viewer scope mismatch.")
    claims = (dict(fireguard_reader=True, fireguard_stream=session["stream"], fireguard_session=binding["demo_id"])
              if role == "viewer" else dict(fg3_role=role, fg3_room=session["rooms"][0],
                                            fg3_acquisition=binding["acquisition_id"]))

    class Operator(credentials.Base):
        def get_credential(self):
            return Credentials(quota_project_id=PROJECT, token=subprocess.check_output(["gcloud.cmd", "auth", "print-access-token", "--quiet"],
                                                              stderr=subprocess.DEVNULL).decode().strip())
    app = firebase_admin.initialize_app(Operator(), {"projectId": PROJECT})
    try:
        if check_missing:
            result = admin.get_users([admin.UidIdentifier(check_missing["uid"]),
                                      admin.EmailIdentifier(check_missing["email"])], app=app)
            if result.users or len(result.not_found) != 2:
                raise Failure("Gateway ID or address still registered. Recovery stopped.")
        user = admin.get_user(identity["uid"], app=app)
        if (not user.email_verified or user.disabled or user.email != identity["email"]
                or {p.provider_id for p in user.provider_data} != {"password"}
                or (user.custom_claims or {}) not in ({}, claims)):
            raise Failure("Account verification or role conflict.")
        if not user.custom_claims and not check_missing:
            admin.set_custom_user_claims(user.uid, claims, app=app)
        if admin.get_user(user.uid, app=app).custom_claims != claims:
            raise Failure("Role not confirmed.")
    finally:
        firebase_admin.delete_app(app)


def setup():
    if not sys.stdin.isatty():
        sys.exit("Run in a private interactive console.")
    base = json.loads((PRIVATE/"wireless-base.json").read_bytes())
    viewer = json.loads((PRIVATE/"viewer.json").read_bytes())
    if base["project"] != PROJECT or viewer["projectId"] != PROJECT or viewer["apiKey"] != base["api_key"]:
        raise Failure("Unexpected project.")
    http = requests.Session()
    http.trust_env = False
    resume = sys.argv[1:] == ["--resume-engine"]
    gateway_only = sys.argv[1:] in (["--resume-gateway"], ["--recover-gateway"])
    devices = resume or gateway_only or sys.argv[1:] == ["--devices"]
    print("FireGuard | Hidden inputs show no characters. Save each password privately.")
    print("Use an email you control. A new account receives a verification link.")
    identities = {}
    for role in ROLES:
        path = PRIVATE/("account-"+role+".json")
        if path.exists():
            identities[role] = json.loads(path.read_bytes())
    if devices and "viewer" not in identities:
        raise Failure("Missing existing viewer.")
    if resume:
        print("Use a separate Engine address. Gmail example: yourname+engine@gmail.com")
        print("Use your own mailbox name. Press Enter to create the new alias account.")
    if gateway_only:
        old = identities.get("gateway") if sys.argv[1:] == ["--recover-gateway"] else None
        assign("engine", identities["engine"], viewer, check_missing=old)
        if old:
            assign("viewer", identities["viewer"], viewer, check_missing=old)
            combined = PRIVATE/"wireless-users.json"
            if (json.loads(combined.read_bytes()) != identities or (PRIVATE/"wireless.json").exists()
                    or (PRIVATE/"MainUnit").exists()):
                raise Failure("Conflicting deployment. Recovery stopped.")
            status("Gateway absent - awaiting owner confirmation")
            print("Missing Gateway:", old["email"])
            if input("Only if you intentionally deleted Gateway, type RECREATE. Otherwise press Enter to stop: ").strip().upper() != "RECREATE":
                raise Failure("Recovery stopped. Missing Gateway identity needs review.")
            assign("engine", identities["engine"], viewer, check_missing=old)
            archive = PRIVATE/("retired-gateway-"+uuid4().hex)
            archive.mkdir()
            combined.rename(archive/combined.name)
            (PRIVATE/"account-gateway.json").rename(archive/"account-gateway.json")
            identities.pop("gateway")
        print("Engine verified. Enter your separate Gateway address and press Enter to create.")
    roles = ("gateway",) if gateway_only else ("engine",) if resume else ROLES[1:] if devices else ROLES
    for role in roles:
        path = PRIVATE/("account-"+role+".json")
        if not devices and role != "viewer" and input(f"Type YES to set up {role} now or Enter to finish: ").strip().upper() != "YES":
            return
        while True:
            try:
                identity, password = account(http, base["api_key"], role, identities.get(role),
                                   {v["email"].casefold() for k,v in identities.items() if k != role})
                identities[role] = identity
                status(role+" - verifying role")
                assign(role, identity, viewer)
                if devices and role == "gateway":
                    gateway_password = password
                status(role+" - verified and ready")
                break
            except ChangeAddress:
                identities.pop(role, None)
                continue
            except Failure as exc:
                status(str(exc))
                if input("Press Enter to retry or type STOP to leave: ").strip():
                    return
                if path.exists():
                    identities[role] = json.loads(path.read_bytes())
        if role == "viewer":
            print("Sign in with your Viewer email and password. Sign out first if a previous session is open.")
            webbrowser.open("http://127.0.0.1:8443/?mode=operational")
    combined = PRIVATE/"wireless-users.json"
    if not combined.exists():
        with combined.open("x", encoding="utf8") as f:
            json.dump(identities, f)
    elif json.loads(combined.read_bytes()) != identities:
        raise Failure("Existing account list differs.")
    if devices:
        import prepare_wireless
        if resume:
            gateway = identities["gateway"]
            while True:
                status("Confirm saved Gateway password for MainUnit")
                gateway_password = getpass("Gateway password (not Engine): ")
                try:
                    result = auth(http, base["api_key"], "signInWithPassword", email=gateway["email"],
                                  password=gateway_password, returnSecureToken=True)
                except Failure as exc:
                    status(str(exc))
                    if str(exc).endswith(" INVALID_LOGIN_CREDENTIALS"):
                        continue
                    raise
                if result["localId"] != gateway["uid"]:
                    raise Failure("Gateway mismatch.")
                assign("gateway", gateway, viewer)
                break
        settings = dict(base, gateway_email=identities["gateway"]["email"], engine_email=identities["engine"]["email"])
        path = PRIVATE/"wireless.json"
        if not path.exists():
            with path.open("x", encoding="utf8") as f:
                json.dump(settings, f)
        elif json.loads(path.read_bytes()) != settings:
            raise Failure("Existing wireless settings differ.")
        status("Preparing private 2.4 GHz Wi-Fi settings")
        prepare_wireless.main(["--firmware"], gateway_password=gateway_password)
        status("Private MainUnit staged")


if __name__ == "__main__":
    try:
        setup()
    except (Exception, KeyboardInterrupt) as exc:
        status(str(exc) if isinstance(exc, Failure) else "Setup paused - "+type(exc).__name__)
