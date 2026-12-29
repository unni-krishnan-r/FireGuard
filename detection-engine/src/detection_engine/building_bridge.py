"""Server-side materialized views of immutable FG3 receipts. No credential discovery or startup hooks."""
import json
import math
import re
from google.cloud import firestore

from .binding import Binding, _unique
from .delivery import _pending, encode, fingerprint, source_notice
from .firestore_emulator import FirestoreEmulator
from .operational import OperationalFirestore


def require(value):
    if not value:
        raise ValueError("untrusted building route or receipt")


def routes(text):
    """Strict, public, offline release inventory. No endpoints supplied by event senders."""
    manifest = json.loads(text, object_pairs_hook=_unique)
    require(set(manifest) == {"schema", "destination", "bindings", "publication", "push"})
    require(manifest["schema"] == "fireguard.buildings.v1" and manifest["publication"] is False
            and manifest["push"] == "dry-run" and type(manifest["bindings"]) is list and manifest["bindings"])
    used, result = set(), {}
    for entry in manifest["bindings"]:
        b = Binding.parse(encode(entry))
        require(b.environment == "operational" and b.relay and b.destination == manifest["destination"])
        require(not re.fullmatch(r"__.*__", b.site))
        room, node = b.nodes[0]
        identifiers = {b.acquisition_id, b.demo_id, b.gateway, node, room}
        require(len(identifiers) == 5 and not used.intersection(identifiers))
        used.update(identifiers)
        result[b.acquisition_id] = b
    return result


def projection(binding, key, receipt):
    """Validate a server-fetched committed receipt. Checksums alone never authenticate a device."""
    body = receipt["body"]
    event = json.loads(body, object_pairs_hook=_unique)
    source = binding.source
    stream = fingerprint(encode([source.name, source.synthetic]))[:16]
    room = event["room"]
    require(room in binding.rooms and event["stream"] == stream and event["notice"] == source_notice(source))
    require(receipt["acquisition_id"] == binding.acquisition_id and receipt["at"] == event["at_s"])
    _pending((key, body, receipt["checksum"], 0, 0, 0),
             {(stream, room): [source.name, source.synthetic, room]}, event["config"])
    payload, kind = event["payload"], event["kind"]
    fg3 = payload["fg3"]
    if kind in ("health", "severity"):
        # These remain available in the session viewer. Silence cannot refresh a sample.
        return None
    require(kind in ("telemetry", "incident"))
    require(fg3.get("transport") == ("rtdb" if binding.relay else None))
    verified = fg3["verified_ms"]
    require(type(verified) is int and 0 < verified <= 8640000000000000)
    row = dict(receipt=key, checksum=receipt["checksum"], acquisition=binding.acquisition_id,
               session=binding.demo_id, gateway=binding.gateway, node=dict(binding.nodes)[room],
               site=binding.site, room=room, at=event["at_s"], verifiedMs=verified, kind=kind)
    if kind == "incident":
        require(receipt["state_room"] == room and receipt["incident"] is True
                and payload["action"] in ("open", "escalate", "close"))
        return dict(row, incident=payload["incident_id"], action=payload["action"], severity=payload["severity"])
    require(receipt["sample_room"] == room and type(fg3["stale_ms"]) is int and fg3["stale_ms"] > 0)
    fields = {}
    for name, low, high in (("temperature_c", -40, 80), ("humidity_pct", 0, 100),
                            ("mq2_adc", 0, 4095), ("flame_adc", 0, 4095)):
        channel = payload["fields"][name]
        value = channel["value"] if channel["quality"] == "valid" else None
        if channel["quality"] == "valid":
            require(type(value) in (int, float) and math.isfinite(value) and low <= value <= high
                    and (not name.endswith("_adc") or type(value) is int))
        fields[name] = dict(value=value, quality=channel["quality"])
    if "publication_ms" in fg3:
        require(binding.relay and fg3["publication_ms"]==20000)
        row["publicationMs"] = fg3["publication_ms"]
    return dict(row, fields=fields, expiresMs=verified+fg3["stale_ms"], severity=fg3["severity"],
                health=fg3["health"], faults=fg3["faults"], incident=fg3["incident"], recovery=fg3["recovery"])


def process_created(sdk, inventory, document):
    """Trusted worker entry point. Never accept the event body or destination from a client."""
    binding = routes(inventory).get(sdk.binding.acquisition_id)
    require(binding == sdk.binding and type(sdk) is OperationalFirestore and not sdk.reporting)
    sdk.guard()
    prefix = f"projects/{sdk.plan.project}/databases/(default)/documents/{sdk.scope}/events/"
    require(document.startswith(prefix))
    return synchronize(sdk, binding, document[len(prefix):])


def synchronize(sdk, binding, key):
    """Re-runnable after remote create, independent of the receiver's sealed outbox ACK."""
    require(re.fullmatch("[a-f0-9]{64}", key) and binding == sdk.binding)
    if binding.source.synthetic:
        require(type(sdk) is FirestoreEmulator)
    else:
        require(type(sdk) is OperationalFirestore and not sdk.reporting and binding.relay)
    sdk.guard()
    source = binding.source
    stream = fingerprint(encode([source.name, source.synthetic]))[:16]
    base = f"environments/{binding.environment}"
    require(sdk.scope == f"{base}/streams/{stream}/sessions/{binding.demo_id}")
    ref = sdk.client.document
    target = f"{base}/buildings/{binding.site}"

    @firestore.transactional
    def apply(tx):
        sdk.guard()
        def read(path):
            return ref(path).get(transaction=tx, retry=None, timeout=sdk.timeout).to_dict()
        require(read(sdk.scope) == binding.public())
        receipt = read(f"{sdk.scope}/events/{key}")
        require(receipt)
        row = projection(binding, key, receipt)
        if row is None:
            return "session-only"
        room = row["room"]
        require(read(f"{target}/routes/{room}") == binding.public())
        if row["kind"] == "incident":
            path = f"{target}/incidents/{room}_{row['incident']}"
        else:
            path = f"{target}/rooms/{room}"
        previous = read(path)
        if previous:
            require(all(previous[k] == row[k] for k in ("session","acquisition","room","node","gateway")))
            if previous["at"] == row["at"]:
                require(previous == row)
                return "duplicate"
            if previous["at"] > row["at"]:
                return "historical"
            require(previous.get("action") != "close")
        sdk.charge("incident" if row["kind"] == "incident" else "other")
        tx.set(ref(path), row)
        return "advanced"

    return apply(sdk.client.transaction(max_attempts=3))
