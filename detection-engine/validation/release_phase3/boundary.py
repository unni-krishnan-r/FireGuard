"""Construct two physically different executions with the same observations at close."""
from pathlib import Path
import tempfile
from unittest.mock import patch
from common import R, SRC, KEYS, RestartRuntime, config, finish, item, reply, send, wire


def run(path,case):
    with RestartRuntime(config(path/case),KEYS) as rt:
        inc=send(rt,wire(1,1,t=66),2).incident_id
        for q in range(2,32):
            if rt.monitor.rooms[SRC,R].clear_count==3:
                break
            snap=send(rt,wire(1,q,g=310+q),2*q)
            assert snap.incident_id==inc
        assert rt.monitor.rooms[SRC,R].clear_count==3
        t=2*q
        normal=wire(1,q,g=310+q)
        rt.process(item(normal,t))
        # Last good proof issued at t+0.10. A new generation may start at t+0.20.
        delayed=reply(rt.requests()[0],normal)
        new=wire(2,1,t=66)
        if case=="visible":
            rt.process(item(new,t+.25))
        outcome=rt.process(item(delayed,t+.50))
        active=rt.health()["active"]
        closed=bool(outcome and outcome[0].transition and outcome[0].transition.action=="close")
        if case=="hidden":
            rt.process(item(new,t+.60))
        if case!="control":
            snap=rt.process(item(reply(rt.requests()[0],new),t+.65))[0]
            assert snap.severity=="CRITICAL"
        return dict(final_safe_q=q,closed=closed,at_receipt_active=active,
                    later_same_incident=rt.monitor.rooms[SRC,R].incident==inc,
                    unobserved_restart=case=="hidden")


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-gap-") as tmp, patch(
            "detection_engine.proof.secrets.token_bytes",lambda n:b"x"*n):
        r={case:run(Path(tmp),case) for case in ("control","hidden","visible")}
        assert r["control"]["closed"] and not r["visible"]["closed"]
        finish("boundary",dict(results=r,strict_receipt_freshness="FAIL" if r["hidden"]["closed"] else "PASS"))
