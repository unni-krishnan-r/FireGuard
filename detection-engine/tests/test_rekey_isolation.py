"""Offline, synthetic key rollover. No protected site or hardware access."""
from dataclasses import replace

import pytest

from detection_engine.proof import CONTROL, Gate, decode_frame, mac
from detection_engine.restart import RestartRuntime
from test_restart import BIND, KEYS, R, SRC, config, reply, send, wire


def test_new_binding_alone_does_not_retire_a_key():
    fresh = replace(BIND, demo_id="00000000-0000-4000-8000-000000000003",
                    acquisition_id="00000000-0000-4000-8000-000000000004")
    raw = wire(9, 1)
    old = Gate(KEYS)
    prior = decode_frame("DATA3,"+raw.hex(), fresh.source, KEYS)
    assert prior.authentic
    old_answer = reply(old.receive(prior, 1).request, raw)
    new_key = bytes([37])*32
    keys = {R: new_key}
    new = Gate(keys)

    def decode(packet):
        return decode_frame("DATA3,"+packet.hex(), SRC, keys)

    assert new.receive(decode(raw), 2).kind == "untrusted"
    assert not new.heads and not new.pending
    # Even identical body bytes must be authenticated with the replacement key.
    current = raw[:-16]+mac(new_key, raw[:-16])
    request = new.receive(decode(current), 3).request
    with pytest.raises(ValueError, match="FG3 proof"):
        decode(old_answer)
    body = b"FG3P"+bytes.fromhex(request[5:].decode())[4:CONTROL.size]
    with pytest.raises(ValueError, match="FG3 proof"):
        decode(body+mac(KEYS[R], body))
    response = decode(body+mac(new_key, body))
    assert new.receive(response, 3.02).kind == "verified"
    assert new.receive(response, 3.03).kind == "unmatched_proof"
    assert new.receive(decode(current), 3.04).kind == "duplicate"


def test_retained_history_rejects_rebinding(tmp_path):
    cfg = config(tmp_path/"retained.sqlite")
    with RestartRuntime(cfg, KEYS) as rt:
        send(rt, wire(9, 1), 2)
        head = rt.gate.heads[R]
    with pytest.raises(ValueError):
        with RestartRuntime(cfg, {**KEYS, R: bytes([37])*32}):
            pytest.fail("a new key was accepted against the prior checkpoint")
    with RestartRuntime(cfg, KEYS) as rt:
        assert rt.gate.heads[R] == head
