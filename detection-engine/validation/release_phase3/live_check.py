"""Future controller-supervised commissioning ONLY. Imports never discover ADC."""
import argparse
from contextlib import closing
from hashlib import sha256
import logging
import os
from pathlib import Path
import time

from detection_engine.binding import Binding
from detection_engine.operational import Commission
from detection_engine.quota import WriteBudget
from detection_engine.runtime_status import SCHEMA, TTL

PROJECT = "fireguard-2027"
REGION = "asia-south1"
RPC = dict(timeout=2, retry=None)


def authorize(args, raw):
    binding=Binding.parse(raw.decode("utf8"))
    consent=f"{args.stage}/{PROJECT}/{REGION}/{binding.demo_id}"
    if (args.stage not in ("metadata","probe") or args.approve!=consent or
            binding.environment!="operational" or binding.destination!=PROJECT+"/"+REGION or
            binding.site!="commissioning" or binding.gateway!="commissioning" or
            not all(n.startswith("probe-") for _,n in binding.nodes) or
            os.getenv("FIREGUARD_PHASE3_APPROVAL")!=consent or
            os.getenv("FIREGUARD_PHASE3_PIN")!=sha256(raw).hexdigest() or
            os.getenv("FIREGUARD_APPROVED_SENDER")!=args.sender or
            os.getenv("FIREGUARD_APPROVED_REPORTER")!=args.reporter):
        raise ValueError("authorization denied")
    return binding


def exercise(plan, stage):
    # Trusted human-approved plan only. Recheck identifiers before any SDK construction.
    if (stage not in ("metadata","probe") or plan.project!=PROJECT or plan.location!=REGION or
            plan.binding.gateway!="commissioning" or plan.binding.site!="commissioning" or
            plan.budget.limit>18000 or plan.budget.reserve<100):
        raise ValueError("invalid commissioning scope")
    plan.validate()
    with closing(plan.event_writer()) as sender, closing(plan.status_writer(plan.binding)) as reporter:
        if stage=="metadata":
            return "metadata_verified"
        if sender.scope!=reporter.scope:
            raise ValueError("scope mismatch")
        # Create-only and version-conditional writes. Never reuse a prior probe.
        sender.guard()
        marker=sender.client.document(sender.scope)
        current=reporter.client.document(reporter.scope+"/runtime/current")
        if marker.get(**RPC).exists or current.get(**RPC).exists:
            raise ValueError("occupied probe")
        sender.charge("marker")
        if marker.create(plan.binding.public(),**RPC).update_time is None:
            raise ValueError("unconfirmed marker")
        for writer in (sender,reporter):
            writer.guard()
            if writer.client.document(writer.scope).get(**RPC).to_dict()!=plan.binding.public():
                raise ValueError("marker mismatch")
        now=time.time_ns()//1_000_000
        data=dict(schema=SCHEMA,binding=plan.binding.public(),acquisition="unavailable",
                  detection="unavailable",storage="unavailable",sync="unavailable",
                  pending=None,deferred=None,dead=None,updated_ms=now,expires_ms=now+TTL*1000)
        reporter.charge("status")
        first=current.create(data,**RPC)
        if first.update_time is None:
            raise ValueError("unconfirmed creation")
        option=reporter.client.write_option(last_update_time=first.update_time)
        reporter.charge("status")
        when=time.time_ns()//1_000_000
        if when<now or when>=data["expires_ms"]:
            raise ValueError("invalid local clock")
        patch=dict(updated_ms=when,expires_ms=when+TTL*1000)
        if current.update(patch,option=option,**RPC).update_time is None:
            raise ValueError("unconfirmed update")
        reporter.guard()
        if current.get(**RPC).to_dict()!=dict(data,**patch):
            raise ValueError("probe mismatch")
        return "marker_and_unavailable_status_verified"


def main():
    logging.disable(logging.CRITICAL)
    parser=argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--stage",required=True,choices=["metadata","probe"])
    for name in ("sender","reporter","approve"):
        parser.add_argument("--"+name,required=True)
    for name in ("binding","ledger"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    try:
        with args.binding.open("rb") as f:
            raw=f.read(4097)
        if len(raw)>4096:
            raise ValueError("binding too large")
        binding=authorize(args,raw)
        budget=WriteBudget(args.ledger,PROJECT)
        plan=Commission(binding,PROJECT,REGION,args.sender,args.reporter,budget,enabled=True)
        print(exercise(plan,args.stage))
    except (Exception,KeyboardInterrupt):
        raise SystemExit("Stopped. Treat any in-flight write as unknown. Inspect the approved scope before retry.") from None


if __name__=="__main__":
    main()
