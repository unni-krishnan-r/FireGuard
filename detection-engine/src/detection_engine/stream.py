from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import UTC, datetime

from .contract import Event, Kind, Source, Values, parse_line, validate
from .continuity import Tracker


class Framer:
    """Consume bounded lines. A None chunk is a connection boundary."""

    def __init__(self, limit: int = 256):
        if limit < 1:
            raise ValueError("invalid frame limit")
        self.limit = limit
        self.buffer = bytearray()
        self.discard = False

    def feed(self, chunk: bytes) -> Iterator[str | Event]:
        for byte in chunk:
            if byte == 10:
                if not self.discard:
                    raw = bytes(self.buffer).removesuffix(b"\r")
                    self.buffer.clear()
                    try:
                        yield raw.decode("ascii")
                    except UnicodeDecodeError:
                        yield Event(Kind.MALFORMED, "decode")
                self.discard = False
            elif not self.discard:
                if len(self.buffer) == self.limit:
                    self.buffer.clear()
                    self.discard = True
                    yield Event(Kind.MALFORMED, "oversize")
                else:
                    self.buffer.append(byte)

    def finish(self) -> Iterator[Event]:
        partial = bool(self.buffer)
        self.buffer.clear()
        self.discard = False
        if partial:
            yield Event(Kind.MALFORMED, "truncated")


def decode(source: Source, chunks: Iterable[bytes | None], limit: int = 256) -> Iterator[Event]:
    """Decode a complete byte stream without advancing any sequence history."""
    framer = Framer(limit)
    for chunk in chunks:
        if chunk is None:
            yield from framer.finish()
            yield Event(Kind.DISCONNECT)
            continue
        for line in framer.feed(chunk):
            item = parse_line(line) if isinstance(line, str) else line
            if not isinstance(item, Values):
                yield item
                continue
            yield validate(item, source, datetime.now(UTC))
    yield from framer.finish()


def ingest(source: Source, chunks: Iterable[bytes | None],
           tracker: Tracker | None = None, limit: int = 256) -> Iterator[Event]:
    tracker = tracker or Tracker()
    for event in decode(source, chunks, limit):
        if event.kind == Kind.ACCEPTED:
            reading = event.reading
            status, gap = tracker.observe(source, reading.room, reading.seq)
            event = replace(event, continuity=status, gap=gap)
        yield event
