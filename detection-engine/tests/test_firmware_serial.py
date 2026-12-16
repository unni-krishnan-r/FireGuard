"""Offline wire vectors from sketch formats. No physical data or private source required."""
import json
from pathlib import Path

import pytest

from detection_engine.contract import Kind, Quality, Source
from detection_engine.stream import ingest


DATA = json.loads((Path(__file__).parent / "fixtures/firmware_serial.json").read_bytes())
SRC = Source("batch-f-fixture", DATA["synthetic"])


@pytest.mark.parametrize("label,line,values", DATA["samples"])
def test_source_format(label, line, values):
    event, = ingest(SRC, [(line + "\n").encode("ascii")])
    assert SRC.synthetic and event.kind == Kind.ACCEPTED
    assert event.reading.room == "B1-F1-R101"
    assert event.reading.uptime_ms is None and event.reading.device_id is None
    for m, value in zip(event.reading.measurements, values, strict=True):
        assert m.value == value, label
        assert m.quality == (Quality.UNAVAILABLE if value is None else Quality.VALID)


@pytest.mark.parametrize("line,kind,reason", DATA["invalid"])
def test_corrupted_wire(line, kind, reason):
    event, = ingest(SRC, [(line + "\r\n").encode("ascii")])
    assert (event.kind, event.reason) == (kind, reason)
    assert not event.continuity


def test_fragmented_interleaved_stream_and_per_room_sequence():
    stream = "".join(line + ("\n" if line.startswith("DATA,") else "\r\n")
                     for line in DATA["interleaved"]).encode("ascii")
    events = list(ingest(SRC, (stream[i:i+7] for i in range(0, len(stream), 7))))
    assert len(events) == len(DATA["interleaved"])
    assert sum(e.kind == Kind.DIAGNOSTIC for e in events) == 4
    assert [(e.reading.room, e.reading.seq, e.continuity, e.gap)
            for e in events if e.reading] == [
        ("B1-F1-R101", 4294967295, "first", 0),
        ("B1-F1-R102", 100, "first", 0),
        ("B1-F1-R101", 0, "rollover", 0),
        ("B1-F1-R102", 100, "duplicate", 0),
        ("B1-F1-R102", 103, "gap", 2),
        ("B1-F1-R102", 1, "possible_restart", 0),
    ]
