"""Two disposable checkpoints. Never access the site, a COM port or Firebase."""
from contextlib import nullcontext
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest

from detection_engine.contract import Event, Kind
from detection_engine.fg3_receipts import LocalViewerRuntime, CommissionedRuntime
from detection_engine.local_view import Projection
from detection_engine.runtime import Config, Input
from test_fg3_commission import exchange, setup_cfg
from test_restart import KEYS, R, item, reply, wire
from test_room_monitor import app

rec = app.recovery
keys = {R: KEYS[R]}


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path/"FireGuard/private/C3D-ESP1"
    work = root/"working"
    work.mkdir(parents=True)
    (root/"plan.sha256").write_bytes(b"lock")
    base = setup_cfg(work/"unused", True).binding
    pinned = replace(base, nodes=base.nodes[:1], relay="fg-example.firebaseio.com")
    local = replace(pinned, destination=None, relay=None)
    monkeypatch.setattr(app, "registration", lambda _: (local, keys))
    monkeypatch.setattr(rec, "registration", app.registration)
    monkeypatch.setattr(rec, "station", lambda _: "test-board")
    monkeypatch.setattr(rec._Protected, "read_bytes", lambda doc: doc.path.read_bytes())
    monkeypatch.setattr(rec, "save_record", lambda path, data: path.write_bytes(data))
    monkeypatch.setattr(rec, "manual_rom", lambda *args: nullcontext(object()))
    monkeypatch.setattr(rec, "inspect_device", lambda *args: 6)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    (root.parent/"commission.json").write_text(json.dumps(dict(binding=pinned.public())))
    for name, floor in [("section1-floor-2", 2), ("section1-before-capture", 4)]:
        (work/(name+".dpapi")).write_text(json.dumps(dict(binding=local.public(), floor=floor,
                                                        inverse=rec.MAX-floor)))
    (work/"section2-confirmed-boot-6.dpapi").write_text(json.dumps(dict(
        binding=local.public(), prior=5, prior_seq=42, expected=6, reason="fixture")))
    def config(name, binding):
        db = work/(name+"-fg3.sqlite")
        db.with_suffix(".origin").write_text(str(time.time()-10000))
        return Config(binding=binding, database=db, continuity=True, telemetry_every=1)
    usb = config("section1", local)
    radio = config("commissioned", pinned)
    with LocalViewerRuntime(usb, keys) as rt:
        for t in (0, 7, 16):
            rt.process(Input(local.source, t, silent_room=R))
    with CommissionedRuntime(radio, keys) as rt:
        exchange(rt, wire(6, 726), 2)
    return SimpleNamespace(root=root, work=work, usb=usb, radio=radio,
                           state=lambda: rec.snapshot(root, local, keys))


def responses(monkeypatch, *values):
    inputs = iter(values)
    monkeypatch.setattr("builtins.input", lambda *args: next(inputs))


def approve(site, monkeypatch, floor=6):
    responses(monkeypatch, str(site.state().minimum()), f"APPROVE ESP1 {R} {floor+1}")
    monkeypatch.setattr(rec, "inspect_device", lambda *args: floor)
    return rec.authorize(site.root, site.usb.binding, keys, site.state(), "MOCK").floor+1


def packet(rt, raw, at):
    return replace(item(raw, at), source=rt.cfg.binding.source)


def test_mounted_wireless_transfer_reopen_and_second_boot(site,monkeypatch):
    generation=approve(site,monkeypatch)
    with LocalViewerRuntime(site.usb,keys) as rt:
        exchange(rt,wire(generation,1),30)
    frozen = site.state().local
    for floor in (11,12):
        before = site.state()
        monkeypatch.setattr(rec,"inspect_device",lambda *args:floor)
        args = (site.root,site.usb.binding,keys,before,"MOCK")
        responses(monkeypatch,str(floor),f"APPROVE ESP1 {R} {floor+1}")
        with pytest.raises(ValueError):
            rec.authorize(*args,mounted=True,wireless=True)
        responses(monkeypatch,str(floor),f"APPROVE ESP1 {R} {floor+1} WIRELESS "+before.pinned.destination)
        after = rec.authorize(*args,mounted=True,wireless=True)
        assert after.transfers == before.transfers+1
        for profile in (False,True):
            with pytest.raises(ValueError):
                after.resume(profile)
        with CommissionedRuntime(site.radio,keys) as rt:
            rt.store.transport="rtdb"
            exchange(rt,wire(floor+1,1,g=-1),floor*10)
        assert site.state().resume(True)==floor+1 and site.state().local==frozen
        with pytest.raises(ValueError):
            site.state().resume(False)
    (site.work/"wireless-restart-00000002.dpapi").unlink()
    with pytest.raises(ValueError):
        site.state()


def test_read_only_preflight_and_divergence(site, monkeypatch, capsys):
    def files():
        return {p.name: p.read_bytes() for p in site.work.iterdir()}
    original = files()
    before = site.state()
    assert before.first == 5 and not before.local.head and before.minimum() == 6
    assert before.resume(True) == 6
    with pytest.raises(ValueError, match="supervised"):
        before.resume(False)
    monkeypatch.setattr(sys, "argv", ["monitor", "--check-state"])
    monkeypatch.setattr(rec, "release", lambda _: None)
    monkeypatch.setattr(app, "ports", lambda: pytest.fail("port enumerated"))
    app.main()
    status = json.loads(capsys.readouterr().out)
    assert status["port_opened"] is False and status["wireless"]["sequence"] == 726
    monkeypatch.setattr(sys, "argv", ["monitor", "--generation", "73"])
    with pytest.raises(SystemExit):
        app.main()
    assert files() == original


@pytest.mark.parametrize("floor,mode", [(6,"MOCK"), (89,"MOCK"), (99,"mounted")])
def test_supervised_monitor_first_commit_and_reopen(site, monkeypatch, capsys, floor, mode):
    before = site.state()
    monkeypatch.setattr(app, "ENGINE", site.root)
    build = site.root/"generated/section1-web"
    build.mkdir(parents=True)
    (build/"index.html").touch()
    monkeypatch.setattr(app, "dashboard", lambda *args: nullcontext((None, None)))
    monkeypatch.setattr(app, "ports", lambda: [dict(vid=0x10c4, pid=0xea60, device="MOCK")])
    monkeypatch.setattr(rec, "inspect_device", lambda *args: floor)
    monkeypatch.setattr(sys, "argv", ["monitor", "--recover-rom", mode])
    answers = [str(floor) if mode == "mounted" else "6", f"APPROVE ESP1 {R} {floor+1}", "GATEWAY"]
    if mode == "mounted":
        answers.insert(0, "ISOLATED ESP1")
        devices = iter(["COM15","COM17"])
        monkeypatch.setattr(app, "ports", lambda: [dict(vid=0x10c4, pid=0xea60, device=next(devices))])
    responses(monkeypatch, *answers)
    def stream(rt, origin, port):
        assert port == ("COM17" if mode == "mounted" else None)
        assert not rt.gate.heads
        # Synthetic packets span 12 s without making the real wall clock wait.
        origin -= 20
        for n in range(1, 7):
            raw = wire(floor+1, n, ms=600000+2000*n, g=-1 if n == 1 else 312)
            yield packet(rt, raw, origin+2*n)
            request, = rt.requests()
            yield packet(rt, reply(request, raw), origin+2*n+.02)
    monkeypatch.setattr(app, "inputs", stream)
    app.main(password="disposable local test")
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert [r["consecutive_full_samples"] for r in rows] == list(range(6))
    assert all(r["verified"] and r["generation"] == floor+1 and r["proof_ms"] == 20 for r in rows)
    after = site.state()
    assert after.resume(False) == floor+1 and after.local.head.seq == 6
    assert after.wireless == before.wireless and after.local.pending >= before.local.pending+6
    with pytest.raises(ValueError, match="supervised"):
        after.resume(True)


def test_mounted_changed_floor_stops_before_approval(site, monkeypatch):
    before = site.state()
    responses(monkeypatch, "92")
    monkeypatch.setattr(rec, "inspect_device", lambda *args: 93)
    with pytest.raises(ValueError, match="inspected floor changed"):
        rec.authorize(site.root, site.usb.binding, keys, before, "MOCK", mounted=True)
    assert site.state() == before


def test_interrupted_authorization_and_incident_continuity(site, monkeypatch):
    assert approve(site, monkeypatch) == 7
    # Stopped before boot. Neither profile can use the protected record as a ticket.
    held = site.state()
    for profile in (True, False):
        with pytest.raises(ValueError):
            held.resume(profile)
    assert approve(site, monkeypatch, 7) == 8
    with LocalViewerRuntime(site.usb, keys) as rt:
        incident = exchange(rt, wire(8, 31, t=66), 30)[0].incident_id
        assert incident
    assert site.state().local.incident
    assert approve(site, monkeypatch, 8) == 9
    with LocalViewerRuntime(site.usb, keys) as rt:
        assert exchange(rt, wire(9, 1, t=66), 50)[0].incident_id == incident
    assert site.state().resume(False) == 9


@pytest.mark.parametrize("problem", ["stale", "changed", "wrong_approval", "expired", "older_log",
                                    "advanced_log", "changed_station", "changed_db", "exhausted"])
def test_revalidation_before_record(site, monkeypatch, problem):
    before = site.state()
    responses(monkeypatch, {"older_log":"5", "advanced_log":"9"}.get(problem, "6"),
              f"APPROVE ESP1 {R} " + ("8" if problem == "wrong_approval" else "7"))
    calls = 0
    def inspect(*args):
        nonlocal calls
        calls += 1
        if problem == "changed_station":
            monkeypatch.setattr(rec, "station", lambda _: "different")
        if problem == "changed_db" and calls == 2:
            with LocalViewerRuntime(site.usb, keys):
                pass
        if problem == "expired":
            clock = iter((1, 122))
            monkeypatch.setattr(rec, "time", SimpleNamespace(monotonic=lambda: next(clock)))
        return {"stale":5, "changed":5+calls, "exhausted":rec.MAX}.get(problem, 6)
    monkeypatch.setattr(rec, "inspect_device", inspect)
    with pytest.raises(ValueError):
        rec.authorize(site.root, site.usb.binding, keys, before, "MOCK")
    assert not list(site.work.glob("local-restart-*"))


@pytest.mark.parametrize("damage", ["missing", "acquisition", "history", "record", "wal", "seal", "chain"])
def test_insufficient_evidence_holds(site, monkeypatch, damage):
    if damage == "missing":
        site.radio.database.with_suffix(".origin").rename(site.work/"missing")
    elif damage == "acquisition":
        path = site.root.parent/"commission.json"
        data = json.loads(path.read_bytes())
        data["binding"]["acquisition_id"] = "10000000-0000-4000-8000-000000000003"
        path.write_text(json.dumps(data))
    elif damage == "history":
        (site.work/"section1-before-capture.dpapi").write_text("{}")
    elif damage == "wal":
        Path(str(site.usb.database)+"-wal").touch()
    elif damage == "seal":
        with sqlite3.connect(site.radio.database) as db:
            db.execute("UPDATE recovery SET seal='damaged'")
        db.close()
    else:
        approve(site, monkeypatch)
        path, = site.work.glob("local-restart-*")
        if damage == "chain":
            path.rename(site.work/"local-restart-00000002.dpapi")
        else:
            path.write_bytes(b"{")
    with pytest.raises((ValueError, OSError)):
        site.state()


def test_owner_lock_released_on_interruption(site):
    with pytest.raises(KeyboardInterrupt), rec.owner(site.root):
        with pytest.raises(OSError), rec.owner(site.root):
            pytest.fail("second owner")
        raise KeyboardInterrupt
    with rec.owner(site.root):
        assert site.state().minimum() == 6


@pytest.mark.parametrize("gen,seq,boot", [(13,1,None), (11,4,None), (12,2,None), (12,4,99), (13,1,7)])
def test_reset_replay_and_rollback(site, gen, seq, boot):
    with LocalViewerRuntime(site.usb, keys) as rt:
        exchange(rt, wire(12, 3), 20)
        rt.gateway_link = "MainUnit connected"
        head = rt.gate.heads[R]
        with pytest.raises(ValueError):
            app.consume(rt, [packet(rt, wire(gen, seq, boot=boot), 22)], 12, None)
        assert not rt.requests() and rt.gate.heads[R] == head
    with LocalViewerRuntime(site.usb, keys) as rt:
        assert rt.gate.heads[R] == head


def test_duplicate_late_proof_peer_boot_and_disconnect(site):
    peer = site.state().wireless.head
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        with pytest.raises(app.PendingReservationHold, match="reservation mismatch") as collision:
            app.consume(rt, [packet(rt, wire(7, 1, boot=7), 20)], 7, None, peer=peer)
        assert "peer boot collision" in collision.value.diagnostic
        assert not rt.requests()
        raw = wire(7, 1)
        def stream():
            yield packet(rt, raw, 22)
            ask, = rt.requests()
            yield packet(rt, reply(ask, raw), 24)
        with pytest.raises(ValueError, match="authentication hold"):
            app.consume(rt, stream(), 7, None)
        assert not rt.gate.heads
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        exchange(rt, raw, 26)
        app.consume(rt, [packet(rt, raw, 28)], 7, None)
        assert not rt.requests() and rt.counts["fg3_verified"] == 1
        rt.process(Input(site.usb.binding.source, 30, Event(Kind.DISCONNECT)))
        assert json.loads(Projection(rt).data)["report"]["acquisition"] == "disconnected"
        exchange(rt, wire(7, 2), 32)
        assert json.loads(Projection(rt).data)["report"]["fg3"][R]["coverage"] == "verified"


@pytest.mark.parametrize("mismatch", [None, "station", "layout", "app", "after"])
def test_gateway_read_only_inspection(mismatch):
    mac=bytes(range(6))
    merged=b"X"*0x10000
    image=b"test"
    reads=[]
    identities=iter([bytes(6) if mismatch=="station" else mac, bytes(6) if mismatch=="after" else mac])
    def digest(start,length):
        reads.append((start,length))
        data=image if start==0x10000 else merged[start:start+length]
        if (mismatch=="app" and start==0x10000) or (mismatch=="layout" and start==0xe000):
            data=b"wrong"
        return hashlib.md5(data).hexdigest()
    rom=SimpleNamespace(read_mac=lambda:next(identities),flash_md5sum=digest)
    if mismatch:
        from section1_reservation import InspectionHold
        with pytest.raises(InspectionHold):
            rec.inspect_gateway(rom,mac.hex(":"),image,merged)
    else:
        rec.inspect_gateway(rom,mac.hex(":"),image,merged)
        assert reads==[(0,0x9000),(0xe000,0x2000),(0x10000,len(image))]
    if mismatch=="station":
        assert not reads


def test_device_mac_and_application_hold():
    from section1_reservation import inspect_rom
    rom = SimpleNamespace(read_mac=lambda: bytes(6), flash_md5sum=lambda *_: hashlib.md5(b"bad").hexdigest())
    for mac in ("different", bytes(6).hex(":")):
        with pytest.raises(ValueError):
            inspect_rom(rom, mac, b"expected", keys[R])


def test_degraded_run_then_unconfirmed_advance_and_same_boot_resume(site, monkeypatch, capsys):
    # Reproduce the observed cursor and channel availability, with a fabricated
    # higher-generation candidate. It must never become an accepted boot.
    expected = approve(site, monkeypatch, 73)
    peer = site.state().wireless.head
    clock = SimpleNamespace(now=299)
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: clock.now))
    candidate = wire(81, 1, ms=2012)
    missing = float("nan")
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        def stream():
            for seq in range(5, 107):
                raw = wire(expected, seq, t=missing, h=missing, g=-1, o=seq % 23, ms=2000*seq+553)
                at = 20+seq*2
                yield packet(rt, raw, at)
                ask, = rt.requests()
                yield packet(rt, reply(ask, raw), at+.037)
                clock.now += 2  # Cross the approval deadline after the first degraded proof.
            yield packet(rt, candidate, 234)

        with pytest.raises(app.PendingReservationHold) as held:
            app.consume(rt, stream(), expected, None, peer=peer, approval_until=300)
        assert not rt.requests() and not rt.gate.pending
        assert rt.counts["fg3_verified"] == 102 and rt.gate.heads[R].seq == 106
        assert "Expected generation 74" in held.value.diagnostic
        assert "Unconfirmed frame generation=81 sequence=1 uptime_ms=2012" in held.value.diagnostic
        assert candidate[-16:].hex() not in held.value.diagnostic
        rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
        assert len(rows) == 102 and all(row["verified"] and row["proof_ms"] == 37 for row in rows)
        assert all(row["health"] == "DEGRADED" and not row["consecutive_full_samples"] for row in rows)
        assert [row["consecutive_verified_samples"] for row in rows] == list(range(1, 103))
        assert rows[-1]["channel_quality"] == dict(temperature_c="unavailable", humidity_pct="unavailable",
                                                   mq2_adc="unavailable", flame_adc="valid")
        assert rows[-1]["uptime_ms"] == 212553
        assert {"GAS_UNAVAILABLE", "TEMP_UNAVAILABLE", "HUM_UNAVAILABLE"} <= set(rows[-1]["faults"])
    saved = site.state()
    assert saved.resume(False) == 74 and saved.local.head.seq == 106
    assert saved.floor == 73 and saved.records == 1
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        assert not rt.gate.pending and rt.gate.heads[R] == saved.local.head
        raw = wire(74, 107, g=-1, ms=214553)
        def resume():
            yield packet(rt, raw, 238)
            ask, = rt.requests()
            yield packet(rt, reply(ask, raw), 238.037)
        app.consume(rt, resume(), saved.resume(False), None, peer=peer)
        resumed = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
        assert resumed[-1]["consecutive_verified_samples"] == 1
    after = site.state()
    assert after.local.head.seq == 107 and after.local.pending > saved.local.pending
    assert after.chain == saved.chain and after.wireless == saved.wireless


@pytest.mark.parametrize("gas,optical", [(-1, 16), (0, 0), (1, 1), (317, 197)])
def test_sensor_availability_independent_of_reservation(site, gas, optical):
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        raw = wire(74, 320, t=float("nan"), h=51, g=gas, o=optical, ms=640000)
        def stream():
            yield packet(rt, raw, 33)
            yield packet(rt, reply(rt.requests()[0], raw), 33.036)
        app.consume(rt, stream(), 74, None)
        current = rt.confirmed.event.reading
        assert current.temperature_c.value is None and current.humidity_pct.value == 51
        assert current.mq2_adc.value == (None if gas == -1 else gas)
        assert current.flame_adc.value == optical
        faults = rt.health()["freshness"][R]["sensor_faults"]
        assert ("GAS_UNAVAILABLE" in faults) == (gas == -1)
        assert ("GAS_SATURATED" in faults) == (gas == 0)
        assert ("OPTICAL_SATURATED" in faults) == (optical == 0)
        assert "OPTICAL_POLARITY_UNKNOWN" in faults


def test_first_commit_interrupted_and_old_proof_rejected(site, monkeypatch):
    assert approve(site, monkeypatch) == 7
    raw = wire(7, 1)
    with pytest.raises(KeyboardInterrupt), LocalViewerRuntime(site.usb, keys) as rt:
        rt.process(packet(rt, raw, 22))
        proof = reply(rt.requests()[0], raw)
        def interrupt(*args):
            raise KeyboardInterrupt
        monkeypatch.setattr(rt.store, "_save_recovery", interrupt)
        rt.process(packet(rt, proof, 22.02))
    state = site.state()
    assert not state.local.head and state.floor == 6
    with pytest.raises(ValueError):
        state.resume(False)
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        with pytest.raises(ValueError, match="authentication hold"):
            app.consume(rt, [packet(rt, proof, 32)], 7, None)
        assert not rt.gate.heads


def test_approval_expires_before_first_proof(site):
    with LocalViewerRuntime(site.usb, keys) as rt:
        rt.gateway_link = "MainUnit connected"
        with pytest.raises(ValueError, match="expired"):
            app.consume(rt, [packet(rt, wire(7, 1), 20)], 7, None, approval_until=0)
        assert not rt.requests() and not rt.gate.heads


def test_handoff_rechecks_peer_before_writes(site, monkeypatch):
    monkeypatch.setattr(app, "ENGINE", site.root)
    build = site.root/"generated/section1-web"
    build.mkdir(parents=True)
    (build/"index.html").touch()
    monkeypatch.setattr(app, "ports", lambda: [dict(vid=0x10c4, pid=0xea60, device="MOCK")])
    monkeypatch.setattr(sys, "argv", ["monitor", "--recover-rom", "MOCK"])
    previous = site.usb.database.read_bytes()
    def respond(prompt=""):
        if prompt.startswith("Type GATEWAY"):
            with CommissionedRuntime(site.radio, keys):
                pass
            return "GATEWAY"
        return "6" if prompt else f"APPROVE ESP1 {R} 7"
    monkeypatch.setattr("builtins.input", respond)
    with pytest.raises(ValueError):
        app.main(password="disposable local test")
    assert previous == site.usb.database.read_bytes()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows CurrentUser protection")
def test_disposable_dpapi_no_clobber(tmp_path):
    file = tmp_path/"test.dpapi"
    payload = b'{"floor":11}'
    rec.save_record(file, payload)
    assert file.read_bytes() != payload and rec.protected(file) == {"floor":11}
    with pytest.raises(FileExistsError):
        rec.save_record(file, b'{}')
    assert rec.protected(file) == {"floor":11}


@pytest.mark.parametrize("count,answer", [(0,""),(2,""),(1,"no"),(1,"ISOLATED ESP1")])
def test_mounted_inspection(site, monkeypatch, count, answer):
    before = site.state()
    adapters = [dict(vid=0x10c4,pid=0xea60,device=f"COM{n+15}") for n in range(count)]
    monkeypatch.setattr(app, "ports", lambda: adapters)
    monkeypatch.setattr(sys, "argv", ["monitor", "--inspect-rom", "mounted"])
    seen = []
    monkeypatch.setattr(rec, "manual_rom", lambda root,port,mac: nullcontext(seen.append(port)))
    responses(monkeypatch, answer)
    if answer == "ISOLATED ESP1":
        app.main()
        assert seen == ["COM15"]
    else:
        with pytest.raises(ValueError, match="isolation hold"):
            app.main()
        assert not seen
    assert site.state() == before


def test_inspection_only_never_starts_recovery(site, monkeypatch, capsys):
    before = site.state()
    monkeypatch.setattr(sys, "argv", ["monitor", "--build", "--inspect-rom", "MOCK"])
    monkeypatch.setattr(rec, "authorize", lambda *args: pytest.fail("approval path reached"))
    monkeypatch.setattr(app.subprocess, "run", lambda *args, **kwargs: pytest.fail("build reached"))
    app.main()
    assert "Observed floor 6. No recovery authorized." in capsys.readouterr().out
    assert site.state() == before
    sys.argv.extend(["--recover-rom", "MOCK"])
    with pytest.raises(SystemExit):
        app.main()


@pytest.mark.parametrize("message,data,category", [
    ("private diagnostic bytes", b"", "esptool FatalError"),
    ("No serial data received.", b"", "no serial reply"),
    ("Invalid head of packet (private)", b"private", "unexpected serial output"),
    ("No serial data received.", b"[TX] radio unavailable\nprivate", "RoomNode application output detected"),
])
def test_sync_failure_sanitized_and_port_released(site, monkeypatch, capsys, message, data, category):
    from unittest.mock import MagicMock
    import section1_reservation as adapter
    class FatalError(Exception):
        pass
    link = MagicMock()
    loader = MagicMock()
    link.read.return_value = data
    loader.return_value.sync.side_effect = FatalError(message)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "esptool", SimpleNamespace(__version__="5.0.0"))
    monkeypatch.setitem(sys.modules, "esptool.targets.esp32", SimpleNamespace(ESP32ROM=loader))
    monkeypatch.setattr(adapter.serial, "Serial", lambda **kwargs: link)
    monkeypatch.setattr(adapter.list_ports, "comports", lambda: [
        SimpleNamespace(device="MOCK", vid=0x10c4, pid=0xea60)])
    monkeypatch.setattr(rec, "manual_rom", adapter.manual_rom)
    monkeypatch.setattr(sys, "argv", ["monitor", "--inspect-rom", "MOCK"])
    with pytest.raises(adapter.InspectionHold) as error:
        app.main()
    assert str(error.value) == f"ROM inspection stopped at ROM sync ({category})."
    loader.return_value.sync.assert_called_once()
    link.write.assert_not_called()
    assert "private" not in str(capsys.readouterr())
    assert link.dtr is link.rts is False
    link.close.assert_called_once()
    loader.return_value.read_mac.assert_not_called()
    assert not site.state().records
