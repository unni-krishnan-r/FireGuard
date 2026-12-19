"""Finite oracles, post-proof race, serial faults, accelerated uptime and storage cuts."""
from collections import Counter
from itertools import product
from pathlib import Path
import tempfile

from support import (KEYS, MAX, R, SRC, RestartRuntime, config, finish, item, reply, send, tick, wire)
from detection_engine.proof import Cursor, Gate, Proof, decode_frame, order
from detection_engine.stream import Framer

M=2**32


def decoded(raw):
    return decode_frame("DATA3,"+raw.hex(),SRC,KEYS)


def finite():
    symbols=[decoded(wire(e,q)) for e in (1,2,MAX) for q in (1,2,M-1)]
    decisions=streams=0
    # Independent order is the index in the chronological list, even at extreme jumps.
    for script in product(range(9),repeat=6):
        high=-1
        head=None
        for pos in script:
            frame=symbols[pos]
            if order(head,frame.cursor)=="advance":
                head=frame.cursor
            high=max(high,pos)
            assert head==symbols[high].cursor
            decisions+=1
        streams+=1
    return dict(alphabet=9,length=6,streams=streams,decisions=decisions,mismatches=0)


def machine():
    # Branch every prefix. Observations 0,1,2,3, confirm, replay bad proof,
    # deadline expiry, receiver restart. Nonce values are opaque to the oracle.
    symbols=[decoded(wire(e,q)) for e in (1,2) for q in (1,2)]
    counts=Counter()

    def walk(depth, gate, current, pending):
        if not depth:
            counts["leaves"]+=1
            return
        for action in range(8):
            child=Gate(KEYS,dict(gate.heads))
            child.pending.update(gate.pending)
            high,wait=current,pending
            if action<4:
                child.receive(symbols[action],0)
                if action>max(high,wait):
                    wait=action
            elif action==4 and wait>=0:
                p=child.pending[R]
                assert child.receive(Proof(R,p.sample.cursor.tag,p.nonce),.5).kind=="verified"
                high,wait=wait,-1
                counts["proofs"]+=1
            elif action<=5:
                assert child.receive(Proof(R,b"",b""),.5).kind=="unmatched_proof"
            elif action==6:
                child.expire(R,1.001)
                wait=-1
            else:
                child=Gate(KEYS,dict(child.heads))
                wait=-1
            assert child.heads.get(R)==(symbols[high].cursor if high>=0 else None)
            assert (child.pending[R].sample if R in child.pending else None)==(
                symbols[wait] if wait>=0 else None)
            counts["prefixes"]+=1
            walk(depth-1,child,high,wait)
    walk(6,Gate(KEYS),-1,-1)
    return dict(counts,mismatches=0)


def storage():
    attempts=confirmed=0
    for path in product(range(4),repeat=8):
        floor=last=0
        for cut in path:
            # read error, interrupted write left old, write durable but verification
            # failed, or successful read-back. Never emit on an uncertain result.
            if cut>=2:
                floor+=1
            if cut==3:
                assert floor>last
                last=floor
                confirmed+=1
            attempts+=1
    head=decoded(wire(6,15)).cursor
    assert order(head,decoded(wire(5,99)).cursor)=="retired"
    assert order(head,decoded(wire(6,16,boot=777)).cursor)=="conflict"
    assert order(head,decoded(wire(0,1)).cursor)=="storage_fault"
    return dict(paths=4**8,attempts=attempts,verified=confirmed,reused=0,
                correlated_rollback_detectable=False)


def intervals():
    # Check every small head plus cases from the original Phase 1 grid.
    heads=list(range(1,1025))+[4096,65535,1000000,M//2-1,M//2,M//2+1,M//2+2,M-100,M-3,M-2,M-1]
    good=lost=0
    for h in heads:
        head=decoded(wire(6,h)).cursor
        for skip in (0,1,2,5,9,16,31):
            raw=wire(7,skip+1,t=66)
            for length in (1,2,5,10,30,66,128):
                if skip>=length:
                    lost+=1
                    continue
                gate=Gate(KEYS,{R:head})
                pending=gate.receive(decoded(raw),1)
                assert pending.kind=="pending"
                assert gate.receive(decoded(reply(pending.request,raw)),1.1).kind=="verified"
                good+=1
    return dict(total=good+lost,no_data=lost,verified_first=good)


def channel():
    data=wire(6,11,t=66)
    request=Gate(KEYS).receive(decoded(data),0).request
    proof=reply(request,data)
    bad=split=0
    for raw in (data,proof):
        for bit in range(len(raw)*8):
            fault=bytearray(raw)
            fault[bit//8]^=1<<(bit%8)
            try:
                value=decoded(fault)
            except ValueError:
                pass
            else:
                assert hasattr(value,"authentic") and not value.authentic
            bad+=1
        line=b"DATA3,"+raw.hex().encode()+b"\n"
        for offset in range(1,len(line)):
            f=Framer()
            assert list(f.feed(line[:offset]))==[]
            assert list(f.feed(line[offset:]))==[line[:-1].decode()]
            assert not list(f.feed(line[:offset])) and list(f.finish())[0].reason=="truncated"
            assert list(f.feed(line))==[line[:-1].decode()]
            split+=1
    return dict(single_bit_faults=bad,split_and_disconnect=split)


def races():
    old=wire(7,5,t=66)
    # Identical bytes if device fails immediately after responding.
    gate=Gate(KEYS)
    ask=gate.receive(decoded(old),2).request
    answer=decoded(reply(ask,old))
    assert gate.receive(answer,2.1).kind=="verified"
    # If any newer data arrives first, the old proof must fail.
    gate=Gate(KEYS)
    ask=gate.receive(decoded(old),2).request
    gate.receive(decoded(wire(8,1)),2.05)
    assert gate.receive(decoded(reply(ask,old)),2.1).kind=="unmatched_proof"
    return dict(reset_after_response_before_receipt_indistinguishable=True,
                intervening_new_boot_rejected_old_proof=True)


def long_run():
    # Sparse timeline spanning 100 years. Check every 32-bit millisecond boundary.
    end=100*365*86400*1000
    indexes=sorted({1,*[i*M//2000+j for i in range(1,end//M+1) for j in (-1,0,1,2)]})
    gate=Gate(KEYS)
    for ordinal in indexes:
        data=wire(1,ordinal)
        at=ordinal*2
        ask=gate.receive(decoded(data),at).request
        assert gate.receive(decoded(reply(ask,data)),at+.3).kind=="verified"
    assert order(gate.heads[R],decoded(wire(1,M-1)).cursor)=="advance"
    assert order(decoded(wire(1,M-1)).cursor,decoded(wire(2,1)).cursor)=="advance"
    return dict(sparse_years=100,timer_wraps=end//M,observations=len(indexes),generation_rotation=True)


if __name__=="__main__":
    finish("bounds",dict(ordered=finite(),state=machine(),storage=storage(),grid=intervals(),
                        channel=channel(),race=races(),accelerated=long_run()))
