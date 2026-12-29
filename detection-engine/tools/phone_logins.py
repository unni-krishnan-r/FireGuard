"""Private, interactive access to the two disposable H5.2 test accounts only."""
import json
import os
from pathlib import Path
import sys

from section1_capture import _Protected

PROJECT = "fireguard-h52-7b4c91"


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty() or not sys.stderr.isatty():
        raise SystemExit("Use your own private Windows console. Redirection is disabled.")
    print(f"FireGuard SIMULATION only · https://{PROJECT}.web.app/")
    print("Keep this terminal off shared screens. Never send passwords through chat.")
    if input("Type SHOW to view the two temporary phone logins here, or Enter to cancel: ") != "SHOW":
        return
    root = Path(os.environ["LOCALAPPDATA"])/"FireGuard/private"/PROJECT
    path = root/"test-users.dpapi"
    if path.is_symlink() or root.is_junction() or root.is_symlink():
        raise SystemExit("Test account path hold")
    users = json.loads(_Protected(path).read_bytes())
    if set(users) != {"occupant","officer"} or any(u["email"] != r+"@example.invalid" for r,u in users.items()):
        raise SystemExit("Test account mismatch")
    for n,role in enumerate(("occupant","officer"),1):
        user=users[role]
        print(f"Phone {n}   {user['email']}    {user['password']}")
    input("Enable notifications on both phones. Press Enter to close this window.")


if __name__ == "__main__":
    main()
