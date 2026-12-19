"""FG3 rule recovery is provisional until a later same-boot exchange corroborates it."""
from dataclasses import dataclass
from math import isfinite
import re

from .fusion import Severity
from .proof import DEADLINE


@dataclass
class Recovery:
    candidate: float | None = None
    # Hold the previous identity beyond a historical close until one more clean witness.
    link: tuple[str, Severity, float] | None = None
    requalify: bool = False

    def interrupt(self):
        self.candidate = None
        self.requalify = False

    def qualify(self, incident, peak, now, requested):
        if self.candidate is None or self.requalify:
            self.candidate = now
            self.requalify = False
            return False
        # Require a challenge *issued* beyond the entire old proof window.
        if requested <= self.candidate + DEADLINE:
            return False
        self.link = incident, peak, now
        self.interrupt()
        return True

    def continuation(self, clean, requested):
        if self.link is None:
            return None
        incident, peak, closed = self.link
        if clean:
            if requested > closed + DEADLINE:
                self.link = None
            return None
        self.link = None
        return incident, peak

    def status(self):
        if self.candidate is not None:
            return "requalifying" if self.requalify else "provisional"
        return "continuity_guard" if self.link else "none"

    @classmethod
    def restore(cls, values, state):
        def instant(value):
            return (state is not None and state.last is not None and
                    type(value) in (int, float) and isfinite(value)
                    and state.start <= value <= state.last)
        candidate, link = values
        if candidate is not None and (not instant(candidate) or not state.incident or link is not None):
            raise ValueError("invalid recovery candidate")
        if link is not None:
            prior, peak, closed = link
            if (not instant(closed) or state.incident or not re.fullmatch("[0-9a-f]{24}", prior)
                    or peak not in ("CRITICAL", "WARNING", "WATCH")):
                raise ValueError("invalid guarded identity")
            link = prior, Severity(peak), closed
        # Pending proof and clean streaks never survive an owner restart.
        return cls(candidate, link, candidate is not None)
