"""Single-instance continuous building worker. No public HTTP ingress or implicit activation."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Queue, Empty
import re
import time

from google.cloud.firestore_v1.base_query import FieldFilter
from google.api_core import exceptions as api
from firebase_admin import exceptions as fb
from .binding import Binding, _unique
from .building_bridge import require, routes, projection
from .building_worker import ProjectionWorker
from .delivery import encode
from .operational import Commission
from .push import Dispatch, FCM, ROLES
from .quota import WriteBudget


def provision(sdk, members):
    """Create only. A mismatch requires independent administrator reconciliation."""
    sdk.guard()
    b = sdk.binding
    root = f"environments/{b.environment}/buildings/{b.site}"
    require(type(members) is dict and members and all(
        re.fullmatch(r"[\w-]{1,128}",uid) and role in ROLES for uid,role in members.items()))
    docs = {f"routes/{room}":b.public() for room in b.rooms}
    docs.update({f"members/{uid}":{"role":role} for uid,role in members.items()})
    require(len(docs)<=450)
    batch = sdk.client.batch()
    changes = 0
    for name, desired in docs.items():
        ref = sdk.client.document(root+"/"+name)
        snap = ref.get(timeout=3,retry=None)
        if snap.exists:
            require(snap.to_dict()==desired)
        else:
            sdk.charge("other")
            batch.create(ref,desired)
            changes += 1
    if changes:
        sdk.guard()
        batch.commit(retry=None,timeout=10)
    return changes


def changes(worker, receive):
    """Reconcile latest sample and last 60 incident transitions, then watch new commits."""
    sdk = worker.sdk
    sdk.guard()
    events = sdk.client.collection(sdk.scope+"/events")
    def update(snapshot, changes, read_time):
        for change in changes:
            if change.type.name=="ADDED":
                receive.put(worker.prefix+change.document.id)
    watches = []
    try:
        for field,value,size in [("incident",True,60),*(("sample_room",r,1) for r in sdk.binding.rooms)]:
            q = events.where(filter=FieldFilter(field,"==",value)).order_by("at",direction="DESCENDING")
            watches.append(q.limit(size).on_snapshot(update))
        return watches
    except BaseException:
        for watch in watches:
            watch.unsubscribe()
        raise


def run(worker, dispatch=None, *, stop=None):
    for attempt in range(7):
        try:
            return _watch(worker,dispatch,stop)
        except (api.ServiceUnavailable,api.DeadlineExceeded,TimeoutError):
            if attempt==6:
                raise
            print("Watch interrupted. Reconnecting.",flush=True)
            time.sleep(min(30,2**attempt))


def watch_registrations(dispatch, registrations):
    require(dispatch.mode=="live" and dispatch.approved)
    dispatch.sdk.guard()
    def changed(snapshot, changes, read_time):
        for change in changes:
            if change.type.name != "REMOVED" and change.document.id in dispatch.approved:
                registrations.put(change.document.id)
    return dispatch.sdk.client.collection(dispatch.base+"/subscriptions").on_snapshot(changed)


def process_registration(dispatch,uid):
    try:
        dispatch.verify_installation(uid)
    except fb.FirebaseError:
        print("Registration unconfirmed. Retry opt-in after 30 seconds.",flush=True)


def register_only(dispatch,stop=None):
    """No incident watcher, projection, outbox polling or alert sends."""
    registrations=Queue()
    watch=watch_registrations(dispatch,registrations)
    try:
        while not stop or not stop.is_set():
            require(watch.is_active)
            try:
                uid=registrations.get(timeout=1)
            except Empty:
                continue
            process_registration(dispatch,uid)
    finally:
        watch.unsubscribe()


def _watch(worker, dispatch, stop):
    receive = Queue()
    sdk = worker.sdk
    def notify(key):
        row = projection(sdk.binding,key,sdk.client.document(sdk.scope+"/events/"+key)
                         .get(timeout=3,retry=None).to_dict())
        if row and row["kind"]=="incident" and row["action"]!="close":
            dispatch.queue(row["room"]+"_"+row["incident"])
    watches = changes(worker,receive)
    registrations = Queue()
    try:
        if dispatch and dispatch.mode=="live":
            watches.append(watch_registrations(dispatch,registrations))
        while not stop or not stop.is_set():
            if not all(w.is_active for w in watches):
                raise api.ServiceUnavailable("watch stopped")
            try:
                worker.submit(receive.get(timeout=.2))
            except Empty:
                pass
            result = worker.poll(notify if dispatch else None)
            if result != "idle":
                print("projection",result,flush=True)
            if dispatch:
                status = dispatch.poll()
                if status!="idle":
                    print("push",status,flush=True)
                if not registrations.empty():
                    process_registration(dispatch,registrations.get_nowait())
    finally:
        for watch in watches:
            watch.unsubscribe()


def main():
    parser = ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("action",choices=["check","provision","watch","test-push","register-push","live-push"])
    parser.add_argument("--inspect",action="store_true",help="print approval digest only")
    parser.add_argument("--pilot",action="store_true",help="require verified cloud time before starting")
    args = parser.parse_args()
    root = args.directory.resolve(strict=True)
    inventory = (root/"inventory.json").read_text(encoding="utf-8-sig")
    def read(name):
        return json.loads((root/name).read_bytes(),object_pairs_hook=_unique)
    config = read("commission.json")
    b = Binding.parse(encode(config["binding"]))
    require(routes(inventory).get(b.acquisition_id)==b and config.get("enabled") is True)
    members = read("members.json")
    if args.action=="check" and members=={}:
        print("Inventory matched. No recipients approved. Provisioning and push are blocked.")
        return
    require(type(members) is dict and members and all(re.fullmatch(r"[\w-]{1,128}",uid)
            and role in ROLES for uid,role in members.items()))
    tests = read("test-recipients.json") if args.action=="test-push" else None
    if args.action=="test-push":
        require(b.destination.split("/")[0]!="fireguard-2027")
        require(type(tests) is dict and len(tests)==2 and set(tests.values())=={"officer","occupant"}
                and all(members.get(u)==role for u,role in tests.items()))
    approval = [inventory,config,members,tests]
    if args.action=="live-push":
        approval.append("installation-proof-v1")
        print("Includes verification probes for fresh opt-ins and live incident delivery.")
    if args.action=="register-push":
        approval.append("verification-only-v1")
        print("Verification probes for fresh opt-ins only. Incident delivery disabled.")
    digest = sha256(encode(approval).encode()).hexdigest()
    context = b.destination+"/"+b.demo_id
    print("Release",context,b.site,b.rooms[0],digest,flush=True)
    if args.action=="check" or args.inspect:
        return
    require(os.environ.get("FIREGUARD_HOST_APPROVAL")==args.action+"/"+digest)
    if args.action.endswith("push"):
        require(os.environ.get("FIREGUARD_PUSH_APPROVAL")==args.action+"/"+context)
        if b.destination.split("/")[0]=="fireguard-2027":
            require(args.pilot)
    config.pop("binding")
    plan = Commission(binding=b,budget=WriteBudget(config.pop("ledger"),config["project"]),**config)
    plan.validate()
    if args.pilot:
        from .pilot import preflight
        plan = preflight(plan)
    with ExitStack() as stack:
        sdk = plan.event_writer()
        stack.callback(sdk.close)
        if args.action=="provision":
            print("Created",provision(sdk,members))
            return
        dispatch = None
        if args.action.endswith("push"):
            provider = FCM(sdk)
            stack.callback(provider.close)
            dispatch = Dispatch(":memory:" if args.action=="register-push" else root/"push.sqlite",
                                sdk,provider,tests=tests,approved=members)
            stack.callback(dispatch.close)
            if args.action=="register-push":
                return register_only(dispatch)
            if args.action=="test-push":
                incident = os.environ["FIREGUARD_TEST_ID"]
                require(re.fullmatch("[a-f0-9]{24}",incident))
                dispatch.queue(b.rooms[0]+"_"+incident)
                until = time.monotonic()+310
                while time.monotonic()<until:
                    outcome = dispatch.poll()
                    if outcome=="idle":
                        if dispatch.db.execute("SELECT 1 FROM deliveries WHERE scope=? AND incident=? AND state='queued'",
                                               (dispatch.scope,b.rooms[0]+"_"+incident)).fetchone():
                            time.sleep(1)
                            continue
                        break
                    print("Test push",outcome,flush=True)
                results = dispatch.db.execute("SELECT state,count(*) FROM deliveries WHERE scope=? AND incident=? GROUP BY state",
                                              (dispatch.scope,b.rooms[0]+"_"+incident)).fetchall()
                print("Provider results",results)
                require(results==[("accepted",2)])
                return
        worker = ProjectionWorker(root/"projection.sqlite",sdk,inventory)
        stack.callback(worker.close)
        run(worker,dispatch)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Worker held: "+type(exc).__name__) from None
