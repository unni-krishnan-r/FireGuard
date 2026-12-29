"""No boards, credentials or operational stores. Full FG3 exchanges use test_restart fixtures."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sqlite3
import subprocess

import pytest

from detection_engine.boot_trial import MAX, OFFER, Trial
from detection_engine.fg3_emulator import FG3EmulatorRuntime
from test_restart import BIND, R, KEYS, config, reply, send, tag, wire

BASE = Path(__file__).resolve().parents[2]
CLANG = Path(r"C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines"
             r"\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\clang++.exe")


def data(raw):
    return "DATA3," + raw.hex()


def offer(trial, magic=b"FG4H", floor=1, boot=3, field=None, inverse=None):
    body = OFFER.pack(magic, R.encode(), floor, MAX-floor if inverse is None else inverse,
                      trial.context if field is None else field, boot.to_bytes(16,"little"))
    return data(body+tag(R,body))


def readback(trial, arm, boot=3, floor=2):
    return offer(trial, b"FG4R",floor,boot,bytes.fromhex(arm[5:])[36:52])


def challenge(trial, raw, at):
    ask = trial.receive(data(raw),at)
    return data(reply((ask+"\n").encode(), raw))


@pytest.fixture
def trial(tmp_path):
    cfg = replace(config(tmp_path/"receiver.sqlite"),binding=replace(BIND,nodes=BIND.nodes[:1]),outbox_limit=50)
    with FG3EmulatorRuntime(cfg,{R:KEYS[R]}) as rt:
        send(rt,wire(1,6),2)
        witness=Trial(rt,tmp_path/"witness.sqlite")
        witness.provision_fixture()
        yield witness


def test_firmware_interop(trial):
    hello=offer(trial)
    arm=trial.receive(hello,3)
    report=readback(trial,arm)
    confirm=trial.receive(report,3.1)
    clang=os.environ.get("FG4_CLANG",str(CLANG))
    if not Path(clang).is_file():
        pytest.skip("set FG4_CLANG to clang++ with wasm support")
    subprocess.run(["node","firmware/tests/boot_trial.mjs",clang],cwd=BASE,check=True,text=True,
                   input=json.dumps(dict(context=trial.context.hex(),hello=hello,arm=arm,
                                         readback=report,confirm=confirm)))


def test_two_restarts_and_no_duplicate_writes(trial):
    for floor in (1,2):
        start=4*floor
        hello=offer(trial,floor=floor,boot=floor+2)
        arm=trial.receive(hello,start)
        assert trial.receive(hello,start+.01)==arm
        report=readback(trial,arm,floor+2,floor+1)
        confirm=trial.receive(report,start+.1)
        assert trial.receive(report,start+.2)==confirm
        assert trial.head()[0]==floor
        with pytest.raises(ValueError):
            trial.receive(data(wire(floor+1,1,boot=99)),start+.3)
        response=challenge(trial,wire(floor+1,1),start+.4)
        assert trial.head()[0]==floor
        trial.receive(response,start+.45)
        assert trial.head()[0]==floor+1
        with pytest.raises(ValueError):
            trial.receive(report,start+.5)
        with pytest.raises(ValueError):
            trial.receive(hello,start+.6)
        trial.receive(challenge(trial,wire(floor+1,2),start+.7),start+.8)
        assert trial.head()[2]==2


def test_power_loss_gaps_and_replay_hold(trial):
    for bad in (offer(trial,floor=0),offer(trial,floor=2),offer(trial,inverse=0),
                offer(trial,boot=2),offer(trial,field=bytes(16)),data(wire(2,1))):
        with pytest.raises(ValueError):
            trial.receive(bad,3)
    hello=offer(trial)
    with pytest.raises(ValueError):
        trial.receive(hello[:-2]+f"{int(hello[-2:],16)^1:02x}",3)
    arm=trial.receive(hello,3)
    # Reopening a receiver connection must not issue a second ticket for a different boot.
    another=Trial(trial.rt,trial.path)
    assert another.receive(hello,3.1)==arm
    for bad in (offer(trial,boot=4),offer(trial,floor=2,boot=4),offer(trial,b"FG4R",2,field=bytes(16)),
                readback(trial,arm,4),data(wire(2,1)),data(wire(1,7))):
        with pytest.raises(ValueError):
            another.receive(bad,3.2)
    another.receive(readback(trial,arm),3.5)
    late=challenge(another,wire(2,1),4)
    another.receive(late,5.2)
    assert trial.head()[0]==1
    with pytest.raises(ValueError):
        another.receive(offer(trial,floor=2,boot=4),5.3)
    another.receive(challenge(another,wire(2,2),6),6.1)
    assert another.head()[0]==2
    with pytest.raises(ValueError):
        another.receive(offer(trial,floor=2,boot=2),6.2)


def test_automatic_restart_after_lost_proof(trial):
    old = challenge(trial, wire(1,7), 3)
    hello = offer(trial)
    for line, at in [(hello,4), (hello[:-2]+f"{int(hello[-2:],16)^1:02x}",5)]:
        with pytest.raises(ValueError):
            trial.receive(line,at)
        assert R in trial.rt.gate.pending and trial.head()[0] == 1
    arm = trial.receive(hello,5)
    assert trial.rt.counts["proof_expired"] == 1
    trial.receive(readback(trial,arm),5.1)
    with pytest.raises(ValueError):
        trial.receive(old,5.2)
    fresh = challenge(trial, wire(2,1,t=float("nan"),g=-1),5.3)
    assert trial.head()[0] == 1
    trial.receive(fresh,5.4)
    assert trial.head()[0] == 2 and trial.rt.health()["active"] == 0


def test_no_automatic_restart_over_critical_evidence(trial):
    challenge(trial,wire(1,7,t=66),3)
    with pytest.raises(ValueError):
        trial.receive(offer(trial),5)
    assert trial.rt.store.unresolved(R) and trial.head()[0] == 1


def test_witness_restore_tamper_or_loss_blocks(trial):
    old=trial.path.read_bytes()
    trial.receive(challenge(trial,wire(1,7),4),4.1)
    trial.path.write_bytes(old)
    with pytest.raises(ValueError):
        trial.receive(offer(trial),5)
    db=sqlite3.connect(trial.path)
    db.execute("UPDATE witness SET body='{}'")
    db.commit()
    db.close()
    with pytest.raises(ValueError):
        trial.receive(offer(trial),6)
    trial.path.unlink()
    with pytest.raises(ValueError):
        trial.receive(offer(trial),7)
    assert not trial.path.exists()
