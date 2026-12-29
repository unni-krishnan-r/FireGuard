"""Read-only cloud preflight before the wireless pilot touches the receiver."""
from dataclasses import replace
from datetime import datetime
from email.utils import parsedate_to_datetime
import math
import time

from google.auth.transport.requests import AuthorizedSession

from .operational import _credentials
from .quota import WriteBudget, quota_day, PACIFIC


def verified_day(before,after,date):
    # Date has whole-second resolution. Bound rather than assume the network delay.
    stamp = parsedate_to_datetime(date).timestamp()
    if not (math.isfinite(stamp) and 0 <= after-before <= 1
            and after-stamp <= 2 and stamp+1-before <= 2):
        print(f"Receiver clock minus provider time {after-stamp:.1f} s, request duration {after-before:.1f} s.")
        raise ValueError("pilot clock hold")
    day = quota_day(stamp)
    local = datetime.fromtimestamp(stamp,PACIFIC)
    if day != quota_day(after) or not 2 <= local.hour*60+local.minute < 1438:
        raise ValueError("pilot quota boundary")
    return day


def preflight(plan):
    """Check the registered database and both principals without publishing a report."""
    plan.validate()
    path = f"projects/{plan.project}/databases/(default)"
    dates = set()
    for principal in (plan.sender,plan.reporter):
        with AuthorizedSession(_credentials(plan,principal)) as http:
            http.trust_env = False
            for attempt in range(3):
                before = time.time()
                r = http.get("https://firestore.googleapis.com/v1/"+path,timeout=6,
                             headers={"Cache-Control":"no-cache"},allow_redirects=False)
                after = time.time()
                if r.status_code!=200:
                    raise ValueError("pilot metadata hold")
                data = r.json()
                if (data["name"]!=path or data["locationId"]!=plan.location
                        or data["type"]!="FIRESTORE_NATIVE" or data["databaseEdition"]!="STANDARD"):
                    raise ValueError("pilot metadata hold")
                if after-before>1 and attempt<2:
                    continue
                dates.add(verified_day(before,after,r.headers["Date"]))
                break
    if len(dates)!=1:
        raise ValueError("pilot clock hold")
    day, = dates
    # Reopen the exact same durable ledger only after independently verifying
    # the Pacific date. This acknowledges a long gap, never a clock rollback.
    budget = WriteBudget(plan.budget.path,plan.project,reviewed_day=day)
    used = budget.usage()
    if sum(used.values()) >= budget.limit-budget.reserve:
        raise ValueError("pilot budget hold")
    print(f"Provider date {day} Pacific. Local reservations {sum(used.values())}/{budget.limit}.")
    return replace(plan,budget=budget)
