"""Extend the unchanged v4 independent disposition oracle to all five-step traces."""
from itertools import product
from pathlib import Path
import tempfile
from unittest.mock import patch
from study import finish
import security

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="fg3-hard-") as tmp:
        path=Path(tmp)
        with patch.object(security,"product",lambda alphabet,repeat:product(alphabet,repeat=5)):
            traces=security.exercise(path)
        assert traces["paths"]==3125 and traces["prefix_checks"]==15625
        finish("operators",dict(traces=traces,actions="ack/verify/reconcile/duplicate/reopen",
               journal_cuts=security.kills(path), flood=security.backlog(path),
               transport_security=security.packets(), seed=security.SEED))
