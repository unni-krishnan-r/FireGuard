"""Seeded transport stress, with hidden schedule and byte-level receiver decisions."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from random import Random
import time

from support import KEYS, ROOMS, SRC, finish, peak, reply, wire
from properties import trace, SEED, LENGTH
from lab import WIRE
from detection_engine.proof import Gate, Proof, decode_frame

N = 3600
WORKERS = 4


def trial(seed):
    start = time.process_time()
    frames, schedule, counts = trace(seed)
    rng = Random(seed ^ 0xF300)
    gate = Gate(KEYS)
    digest = sha256()
    high = Counter()
    prior = {}
    # An observation is fresh for this model iff it is still the node's latest
    # acquisition when challenged. Response latency is below one sample period.
    for n,(tick,_,room,ordinal,data,critical,epoch) in enumerate(frames):
        _,_,_,_,e,q,ms,t,h,g,o = WIRE.unpack(data)
        packet = wire(e,q,room,t,h,g,o,ms=ms)
        digest.update(tick.to_bytes(4,"little")+packet)
        at = tick*2 + (n+1)*.002
        current = tick<=LENGTH and schedule[tick-1][room]==epoch and tick==ordinal
        retired = schedule[min(tick,LENGTH)-1][room]!=epoch
        counts["arrivals"]+=1
        counts["critical_arrivals"]+=critical
        counts["retired"]+=retired
        counts["retired_critical"]+=retired and critical
        counts["inflight_nonlatest"]+=not current
        loss = rng.random()
        corrupt = rng.random() < .011
        if corrupt:
            # Flip only a tag bit. The underlying measurement remains readable.
            packet = packet[:-1]+bytes([packet[-1]^1])
            counts["corrupted"]+=1
        before = dict(gate.heads)
        frame = decode_frame("DATA3,"+packet.hex(),SRC,KEYS)
        outcome = gate.receive(frame,at)
        assert outcome.sample and outcome.sample.event.reading.room==room
        counts["classified_retired" if outcome.kind=="retired" else outcome.kind]+=1
        if corrupt:
            assert outcome.kind=="untrusted"
        if critical:
            assert outcome.sample.event.reading.temperature_c.value==66
            counts["evidence_returned"]+=1
        # Inject an old correctly signed proof directly into the operational gate.
        if room in prior and rng.random()<.12:
            replay = gate.receive(prior[room],at)
            assert replay.kind=="unmatched_proof"
            counts["replayed_proof"]+=1
        if outcome.request and current:
            if .08 <= loss < .15:
                counts["proof_lost"]+=1
            elif loss < .08:
                counts["challenge_lost"]+=1
            else:
                response = reply(outcome.request,packet)
                proof = decode_frame("DATA3,"+response.hex(),SRC,KEYS)
                assert isinstance(proof,Proof)
                prior[room] = proof
                # Responses > deadline are exercised separately, without
                # moving later arrivals backwards within a shared trace.
                result = gate.receive(proof,at)
                counts["verified_retired"]+=result.kind=="verified" and retired
                counts["ordering_errors"]+=result.kind!="verified" or ordinal<=high[room]
                assert result.kind=="verified" and ordinal>high[room] and not retired,(seed,n)
                high[room]=ordinal
                counts["verified"]+=1
                counts["verified_critical"]+=critical
                assert all(gate.heads.get(r)==before.get(r) for r in ROOMS if r!=room)
                continue
        elif outcome.request:
            counts["no_longer_latest"]+=1
        assert gate.heads==before
    assert counts["evidence_returned"]==counts["critical_arrivals"]
    return counts,digest.digest(),time.process_time()-start,peak()


def simulate():
    rows = [Counter(),Counter()]
    digests = [sha256(),sha256()]
    mem=cpu=0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i,(counts,digest,seconds,mb) in enumerate(pool.map(trial,range(SEED,SEED+N),chunksize=10)):
            k = int(i>=480)
            rows[k].update(counts)
            digests[k].update(digest)
            cpu+=seconds
            mem=max(mem,mb)
    assert rows[0]["arrivals"]==140546 and rows[1]["arrivals"]>1_000_000-140546
    return dict(first_seed=SEED,seeds=N,workers=WORKERS,worker_cpu_s=round(cpu,3),
        peak_worker_mib=mem,phase1_schedules=rows[0],new_schedules=rows[1],total=rows[0]+rows[1],
        input_hashes=[d.hexdigest() for d in digests],
        verified_retired=sum(c["verified_retired"] for c in rows),
        ordering_mismatches=sum(c["ordering_errors"] for c in rows))


if __name__=="__main__":
    finish("transport",simulate())
