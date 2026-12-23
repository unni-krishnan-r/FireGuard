"""Immutable, explicitly selected registration for a single v2 acquisition."""
from dataclasses import asdict, dataclass
import json
import re
from uuid import UUID

from .contract import ROOM, Source

ALIAS = re.compile(r"[A-Za-z0-9_-]{1,48}")


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate registration key")
    return dict(pairs)


@dataclass(frozen=True)
class Binding:
    site: str
    environment: str
    gateway: str
    demo_id: str
    acquisition_id: str
    nodes: tuple[tuple[str, str], ...]
    destination: str | None = None
    relay: str | None = None

    @classmethod
    def parse(cls, text):
        try:
            data = json.loads(text, object_pairs_hook=_unique)
            nodes = data.pop("nodes")
            return cls(**data, nodes=tuple(sorted(nodes.items())))
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid registration") from exc

    def __post_init__(self):
        if self.relay is not None:
            if (not self.destination or len(self.nodes) != 1 or not re.fullmatch(
                    re.escape(self.destination.split("/")[0]) +
                    r"(?:-default-rtdb)?(?:\.firebaseio\.com|\.[a-z0-9-]+\.firebasedatabase\.app)", self.relay)):
                raise ValueError("invalid project Realtime Database endpoint")
        if self.destination is not None and (self.environment != "operational" or not re.fullmatch(
                r"(?!demo-)[a-z][a-z0-9-]{4,28}[a-z0-9]/[a-z]+-[a-z]+[0-9]+", self.destination)):
            raise ValueError("invalid pinned project/location")
        for value in (self.demo_id, self.acquisition_id):
            uid = UUID(value)
            if uid.version != 4 or str(uid) != value:
                raise ValueError("expected canonical v4 UUID")
        if (self.environment not in ("synthetic", "operational")
                or self.demo_id == self.acquisition_id or not ALIAS.fullmatch(self.site)
                or not ALIAS.fullmatch(self.gateway) or type(self.nodes) is not tuple
                or not 1 <= len(self.nodes) <= 3
                or any(type(pair) is not tuple or len(pair) != 2 for pair in self.nodes)
                or len(set(self.rooms)) != len(self.nodes)
                or len({node for _, node in self.nodes}) != len(self.nodes)
                or any(not ROOM.fullmatch(room) or len(room) > 15 or not ALIAS.fullmatch(node)
                       for room, node in self.nodes)):
            raise ValueError("invalid session or registration")

    @property
    def source(self):
        if self.relay:
            return Source("fg3-gateway:" + self.gateway, False)
        mock = self.environment == "synthetic"
        return Source(("mock-serial:" if mock else "gateway:") + self.gateway, mock)

    @property
    def rooms(self):
        return tuple(room for room, _ in self.nodes)

    def public(self):
        data = {**asdict(self), "nodes": dict(self.nodes)}
        if self.destination is None:
            del data["destination"]
        if self.relay is None:
            del data["relay"]
        return data
