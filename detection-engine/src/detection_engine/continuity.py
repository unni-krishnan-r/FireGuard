from collections import OrderedDict
from dataclasses import dataclass, field

from .contract import MOD, Source


@dataclass
class History:
    head: int
    seen: set[int] = field(default_factory=set)
    missing: set[int] = field(default_factory=set)


class Tracker:
    """Bounded high-water marks and recent holes per source and room."""

    def __init__(self, capacity: int = 256, window: int = 64):
        if capacity < 1 or not 1 <= window <= 4096:
            raise ValueError("invalid history bounds")
        self.capacity = capacity
        self.window = window
        self.histories: OrderedDict[tuple[Source, str], History] = OrderedDict()

    def observe(self, source: Source, room: str, seq: int) -> tuple[str, int]:
        key = source, room
        h = self.histories.get(key)
        if h is None:
            if len(self.histories) == self.capacity:
                self.histories.popitem(last=False)
            self.histories[key] = History(seq, {seq})
            return "first", 0
        self.histories.move_to_end(key)
        delta = (seq - h.head) % MOD
        if seq in h.seen:
            return "duplicate", 0
        if seq in h.missing:
            h.missing.remove(seq)
            h.seen.add(seq)
            return "late_fill", 0
        if seq == 1 and h.head > 1 and delta >= MOD // 2:
            self.histories[key] = History(seq, {seq})
            return "possible_restart", 0
        if delta >= MOD // 2:
            if MOD - delta <= self.window:
                h.seen.add(seq)
            return "out_of_order", 0

        wrapped = seq < h.head
        h.head = seq
        h.seen = {s for s in h.seen if (seq - s) % MOD <= self.window}
        h.seen.add(seq)
        h.missing = {s for s in h.missing if (seq - s) % MOD <= self.window}
        h.missing.update((seq - i) % MOD for i in range(1, min(delta, self.window + 1)))
        if delta > 1:
            return "rollover_gap" if wrapped else "gap", delta - 1
        return "rollover" if wrapped else "next", 0
