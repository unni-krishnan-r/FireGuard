from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock

import numpy as np
import pytest

from detection_engine.advisory import CLASSES, FORMAT, SCHEMA, load, vector
from detection_engine.contract import Source
from detection_engine.corpus import Design, NOTICE, generate, read_runs
from detection_engine.delivery import Ack, MockBackend
from detection_engine.evaluation import classification, evaluate, incidents
from detection_engine.fusion import Severity
from detection_engine.lab import arguments, run
from detection_engine.research import decision, extract, train
from detection_engine.runtime import Config, Input, Runtime, replay_file
from detection_engine.settings import Settings, Polarity
from detection_engine.stream import decode

CFG = Config(settings=Settings(polarity=Polarity.FALLING))
SRC = Source("private/path/not-to-log", True)
ROOM = "B1-F1-R11"


def sample(seq, at, gas=320, room=ROOM):
    event, = decode(SRC, [f"DATA,{room},{seq},25.0,55.0,{gas},1850\n".encode()])
    return Input(SRC, at, event)


@pytest.fixture(scope="module")
def fitted(tmp_path_factory):
    path = tmp_path_factory.mktemp("corpus")
    dataset = path/"data"
    generate(dataset, Design(46, (2, 1, 2), 80))
    metrics = train(dataset, path/"fit")
    return dataset, path/"fit/forest.model.json", metrics["sha256"]


def test_corpus_partitions_and_reproduction(fitted, tmp_path):
    data, _, _ = fitted
    more = generate(tmp_path/"again", Design(46, (2, 1, 2), 80))
    groups = [list(read_runs(data, part)) for part in more["groups"]]
    assert (data/"manifest.json").read_bytes() == (tmp_path/"again/manifest.json").read_bytes()
    for key in ("seed", "room", "run"):
        assert len({r[key] for g in groups for r in g}) == 75
    assert {g["shift"] for g in groups[2]} == {True, False}
    assert all(r["notice"] == NOTICE for g in groups for r in g)


def test_no_metadata_inputs_or_future_leakage():
    assert all(s.split(".")[0] in {"temperature_c", "humidity_pct", "mq2_adc", "flame_adc"}
               for s in SCHEMA)
    def simulate_future(gas):
        with Runtime(CFG) as rt:
            prefix = [vector(rt.process(sample(i, i))[0]) for i in range(1, 8)]
            rt.process(sample(8, 8, gas))
            return prefix
    np.testing.assert_equal(simulate_future(3500), simulate_future(-1))


def test_fit_and_portable_score(fitted, tmp_path):
    data, model, sha = fitted
    info = json.loads(model.read_text())
    assert info["train_rows"] == len(extract(data, "train").y)
    assert "test" not in info["corpus_hashes"]
    assert train(data, tmp_path/"fit")["sha256"] == sha
    forest = load(model, sha)
    assert 0 <= forest.score([float("nan")]*len(SCHEMA)) <= 1
    assert sum(info["importance"].values()) == pytest.approx(1)


def test_independent_evaluation(fitted, tmp_path):
    data, model, sha = fitted
    report = evaluate(data, model, sha, tmp_path/"report")
    result = json.loads((tmp_path/"report/metrics.json").read_text())
    for name in ("ml", "rule", "hybrid", "majority", "stump"):
        m = result["metrics"][name]
        assert sum(map(sum, m["records"]["matrix"])) == report["rows"]
        assert m["episodes"]["detected"] + m["episodes"]["missed"] == 4
    assert result["metrics"]["hybrid"]["records"]["matrix"][1][1] >= (
        result["metrics"]["rule"]["records"]["matrix"][1][1])
    assert NOTICE in (tmp_path/"report/comparison.svg").read_text(encoding="utf8")
    assert NOTICE in (tmp_path/"report/tradeoff.svg").read_text(encoding="utf8")


def test_streaming_batch_parity(fitted):
    data, model, sha = fitted
    batch = extract(data, "test")
    forest = load(model, sha)
    ml, hybrid = decision(batch, [forest.score(x) for x in batch.x], forest.threshold)
    cfg = replace(CFG, mode="hybrid", model=model, trusted_sha256=sha)
    index = 0
    for run_data in read_runs(data, "test"):
        source = Source(run_data["run"], True)
        with Runtime(cfg) as rt:
            assert rt.health()["effective"] == "hybrid"
            for at, wire, delivered, target in run_data["rows"]:
                if not delivered:
                    rt.process(Input(source, at, silent_room=run_data["room"]))
                    continue
                event, = decode(source, [wire.encode("ascii")])
                snap, advice = rt.process(Input(source, at, event))
                np.testing.assert_equal(np.asarray(vector(snap)), batch.x[index])
                assert target == batch.y[index]
                assert (advice.score is not None) == batch.available[index]
                assert (advice.rule_review, advice.ml_review, advice.hybrid_review) == (
                    batch.rules[index], ml[index], hybrid[index])
                index += 1
    assert index == len(batch.y)
    return None


def test_no_advisory_or_clear_on_missing_measurements(fitted):
    _, model, sha = fitted
    with Runtime(replace(CFG, mode="hybrid", model=model, trusted_sha256=sha)) as rt:
        opening, _ = rt.process(sample(1, 0, 2300))
        for i in range(2, 30):
            wire = f"DATA,{ROOM},{i},nan,nan,-1,-1\n".encode()
            event, = decode(SRC, [wire])
            snap, advice = rt.process(Input(SRC, i, event))
            assert snap.incident_id == opening.incident_id and snap.severity == Severity.CRITICAL
            assert snap.health == "DEGRADED" and advice.score is None
            assert advice.hybrid_review and not advice.ml_review


def test_metric_edge_cases():
    result = classification(np.array([0, 1, 1, 0]), np.array([False, True, False, True]))
    assert result["matrix"] == [[1, 1], [1, 1]]
    assert result["report"]["macro"]["f1"] == 0.5
    group = dict(start=2, stop=8, duration=10, positive=True, begin=0, end=10)
    mock = MagicMock(times=np.arange(10))
    flags = np.array([1, 1, 1, 0, 1, 0, 1, 0, 1, 0])
    r = incidents(mock, flags, [group])
    assert (r["duplicates"], r["nuisance"], r["latency_s"]["mean"]) == (1, 2, 2)
    assert incidents(mock, np.zeros(10), [group])["missed"] == 1


@pytest.mark.parametrize("change", [
    {"format": "other"}, {"features": ["seed"]}, {"classes": []}, {"polarity": "rising"},
    {"threshold": float("nan")}, {"trees": [[[0, 0, 1, 1], [0]]]},
    {"trees": [[[0, 0, 0, 2], [0], [1]]]}, {"trees": [[[2.0]]]}, {"trees": []},
])
def test_model_schema(tmp_path, change):
    path = tmp_path/"forest.json"
    obj = dict(format=FORMAT, features=SCHEMA, classes=CLASSES, threshold=.5, polarity="falling",
               rule_version=CFG.settings.version, fill=[0]*len(SCHEMA), trees=[[[0.2]]])
    obj.update(change)
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        load(path, hashlib.sha256(path.read_bytes()).hexdigest())


def test_untrusted_and_missing(fitted, tmp_path, caplog):
    _, model, sha = fitted
    bad = tmp_path/"bad"
    bad.write_bytes(b"\x80\x04not-json")
    for p, pin in [(model, "0"*64), (tmp_path/"missing", sha), (bad, hashlib.sha256(bad.read_bytes()).hexdigest())]:
        with Runtime(replace(CFG, mode="hybrid", model=p, trusted_sha256=pin)) as rt:
            assert rt.health()["effective"] == "rule"
            assert rt.process(sample(1, 0, 2300))[1].hybrid_review
    assert str(tmp_path) not in caplog.text


def test_model_failure_never_suppresses(fitted):
    _, model, sha = fitted
    with Runtime(replace(CFG, mode="hybrid", model=model, trusted_sha256=sha)) as rt:
        rt.advisor.model.score = lambda row: 0
        snap, a = rt.process(sample(1, 1, 2300))
        assert snap.severity == Severity.CRITICAL and a.hybrid_review and not a.ml_review
        rt.advisor.model.score = MagicMock(side_effect=RuntimeError("offline"))
        snap2, b = rt.process(sample(2, 2, 2200))
        assert snap2.incident_id == snap.incident_id and b.hybrid_review and b.score is None
        assert rt.health()["inference_failures"] == 1


@pytest.mark.parametrize("config", [dict(queue_size=0), dict(outbox_limit=3), dict(mode="auto"),
                                    dict(timeout=float("inf")), dict(retries=-1), dict(baud=0)])
def test_settings(config):
    with pytest.raises(ValueError):
        replace(CFG, **config)


def test_durable_active_retention_and_replay(tmp_path):
    cfg = replace(CFG, database=tmp_path/"test.sqlite")
    with Runtime(cfg) as first:
        opening, _ = first.process(sample(10, 1, 2400))
        assert opening.incident_id
        first.process(Input(SRC, 60, silent_room=ROOM))
        count = first.store.counts()
    with Runtime(cfg) as second:
        assert second.health()["active"] == 1
        assert second.process(sample(10, 1, 2400)) is None
        assert second.process(sample(10, 61, 2400)) is None
        assert count == second.store.counts()
        for i in range(11, 16):
            s, _ = second.process(sample(i, i+60))
        assert s.transition.action == "close"
        assert s.transition.incident_id == opening.incident_id
        assert s.severity == Severity.UNKNOWN
        assert second.store.deliver(MockBackend()) > 0
    with Runtime(cfg) as third:
        assert third.health()["active"] == third.store.counts()["pending"] == 0


@pytest.mark.parametrize("damage", ["format", "data", "pending", "bytes", "config"])
def test_bad_db_rejected(tmp_path, damage):
    cfg = replace(CFG, database=tmp_path/"test.sqlite")
    with Runtime(cfg) as rt:
        rt.process(sample(1, 1, 2200))
    if damage == "bytes":
        cfg.database.write_bytes(b"corrupt database contents")
    elif damage == "config":
        cfg = replace(cfg, settings=replace(cfg.settings, persistence=6))
    else:
        commands = {"format": "PRAGMA user_version=42", "data": "update rooms set body='{}'",
                    "pending": "update pending set checksum='bad'"}
        db = sqlite3.connect(cfg.database)
        db.execute(commands[damage])
        db.commit()
        db.close()
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        Runtime(cfg)


def test_capacity_preserves_incident(tmp_path):
    cfg = replace(CFG, settings=replace(CFG.settings, capacity=1), database=tmp_path/"test.sqlite")
    with pytest.raises(OverflowError), Runtime(cfg) as rt:
        rt.process(sample(1, 0, 2500))
        rt.process(sample(1, 0, room="B1-F1-R12"))
    with Runtime(cfg) as rt:
        assert rt.health()["active"] == 1


def test_delivery_backoff_wrong_ack_and_restart(tmp_path):
    cfg = replace(CFG, database=tmp_path/"test.sqlite", telemetry_every=1)
    mock = MockBackend()
    with Runtime(cfg) as rt:
        # A rail also changes STARTUP to DEGRADED, emitting the fourth (health) message.
        rt.process(sample(1, 1, 4095))
        assert rt.store.counts()["pending"] == 4
        # Simulate lost ACK after receiver processed a valid payload.
        def wrong_ack(msg):
            mock.send(msg)
            return Ack("wrong", True)
        backend = MagicMock()
        backend.send.side_effect = wrong_ack
        assert rt.store.deliver(backend, now=0) == 0
    with Runtime(cfg) as rt:
        assert rt.store.deliver(mock, now=.9) == 0
        assert rt.store.deliver(mock, now=1) == 4
        assert rt.store.deliver(mock, now=2) == 0
    assert len(mock.received) == 4 and SRC.name not in json.dumps(mock.received)


def test_outbox_rollback(tmp_path):
    cfg = replace(CFG, database=tmp_path/"full.sqlite", outbox_limit=4, telemetry_every=1)
    with pytest.raises(OverflowError), Runtime(cfg) as rt:
        rt.process(sample(1, 0, 4095))
        rt.process(sample(2, 2, 2300))
    with Runtime(cfg) as rt:
        assert rt.store.counts()["pending"] == 4
        assert rt.monitor.tracker.histories[SRC, ROOM].head == 1
        assert rt.store.deliver(MockBackend()) == 4
        assert rt.process(sample(2, 2, 2300))


def test_bounded_retries(tmp_path):
    with Runtime(replace(CFG, database=tmp_path/"retry.sqlite", telemetry_every=1)) as rt:
        rt.process(sample(1, 0))
        mock = MagicMock()
        mock.send.side_effect = OSError()
        for t in [0, 0.1, 1, 2, 3, 6, 7, 20]:
            rt.store.deliver(mock, now=t)
        assert mock.send.call_count == 4 and rt.store.counts()["dead"] == 1


def test_backpressure_flush_and_shutdown():
    rt = Runtime(replace(CFG, queue_size=1))
    with rt:
        assert rt.submit(sample(1, 1))
        assert not rt.submit(sample(2, 2))
        rt.consume([sample(2, 2), sample(3, 3)])
        assert rt.submit(sample(4, 4))
    assert rt.closed and rt.counts["processed"] == 4
    with pytest.raises(RuntimeError):
        rt.submit(sample(5, 5))


def test_mock_serial_timeout_disconnect_cleanup(monkeypatch):
    monkeypatch.setattr("detection_engine.sources.time.sleep", lambda _: None)
    dev = MagicMock()
    dev.__enter__.return_value = dev
    dev.read.side_effect = [b"DATA,B1-F1-R11,1,60.0,55.0,320,1800\n", b"", b"DATA,x", OSError()]
    opener = MagicMock(side_effect=[dev, OSError()])
    cfg = replace(CFG, retries=1)
    with Runtime(cfg) as rt:
        rt.consume_serial("MOCK", SRC, (ROOM,), opener=opener,
                          clock=iter(range(0, 200, 5)).__next__)
        assert rt.counts["queue_peak"] == 1
        assert rt.counts["disconnect"] == 2 and rt.counts["malformed"] == 1
        assert rt.health()["active"] == 1
        assert rt.monitor.rooms[SRC, ROOM].health == "OFFLINE"
    dev.__exit__.assert_called_once()


def test_demo_replay_and_health(tmp_path, fitted):
    _, model, sha = fitted
    out = tmp_path/"demo"
    result = run(arguments(["demo", "--model", str(model), "--sha256", sha, "--out", str(out)]))
    assert result["pending"] == 0 and result["effective"] == "hybrid"
    assert set(result["kinds"]) == {"health", "telemetry", "incident", "severity"}
    docs = Path(__file__).resolve().parents[1]/"docs"
    examples = json.loads((docs/"proposal-examples.json").read_bytes())
    schema = json.loads((docs/"proposal-v1.schema.json").read_bytes())
    delivered = [json.loads(s) for s in (out/"mock.jsonl").read_bytes().splitlines()]
    assert len(set(m["idempotency_key"] for m in delivered)) == result["mock_acknowledged"]
    assert {m["kind"] for m in examples} == set(result["kinds"])
    for msg in examples + delivered:
        assert set(msg) == set(schema["required"])
        assert msg["schema"] == schema["properties"]["schema"]["const"]
        assert msg["synthetic"] and msg["notice"] == NOTICE
        assert set(msg["payload"]["advisory"]) == set(schema["$defs"]["advisory"]["required"])
        branch = "then" if msg["kind"] == "telemetry" else "else"
        assert set(schema[branch]["properties"]["payload"]["required"]) <= set(msg["payload"])
    assert run(arguments(["health", "--db", str(out/"state.sqlite")]))["rooms"] == 3
    with Runtime(CFG) as rt:
        rt.consume(replay_file(out/"dataset/gateway.csv", source=SRC))
        assert rt.counts["processed"] == result["counters"]["processed"]


def test_seeded_faults_and_recovery():
    from random import Random
    def replay():
        rng = Random(123)
        with Runtime(replace(CFG, queue_size=4)) as rt:
            for i in range(1, 2001):
                seq = max(i-rng.choice([0, 0, 0, 0, 1, 3]), 0)
                gas = rng.choice([320, -1, 4100, 300, 2300])
                if i % 40 == 0:
                    rt.process(Input(SRC, i*20, silent_room=ROOM))
                else:
                    rt.process(sample(seq, i*20, gas))
                if rt.monitor.rooms[SRC, ROOM].incident:
                    assert rt.health()["active"] == 1
            assert rt.counts["ignored_temporal"] > 0 and rt.counts["invalid"] > 0
            return rt.health()
    assert replay() == replay()


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), -0.1, 1.1, True])
def test_bad_prediction_then_silence(fitted, bad):
    _, path, pin = fitted
    with Runtime(replace(CFG, mode="hybrid", model=path, trusted_sha256=pin)) as rt:
        opening, _ = rt.process(sample(1, 0, 2300))
        rt.advisor.model.score = lambda row: bad
        snap, advice = rt.process(sample(2, 1, 2300))
        assert advice.hybrid_review and advice.score is None
        assert rt.health()["effective"] == "rule"
        silent, _ = rt.process(Input(SRC, 120, silent_room=ROOM))
        assert silent.incident_id == snap.incident_id == opening.incident_id
        assert silent.incident_id and silent.severity == Severity.CRITICAL


def test_portable_inputs(fitted):
    _, path, pin = fitted
    model = load(path, pin)
    for value in (np.inf, -np.inf, True):
        with pytest.raises(ValueError):
            model.score([value]*len(SCHEMA))


def test_pinned_damage(fitted, tmp_path):
    _, path, pin = fitted
    original = path.read_bytes()
    obj = json.loads(original)
    target = tmp_path/"forest.json"

    def reject(raw):
        target.write_bytes(raw)
        with pytest.raises(ValueError):
            load(target, hashlib.sha256(raw).hexdigest())

    reject(original[:-3])
    reject(b'{"threshold":0.9,' + original[1:])
    reject(original + b" "*8_000_000)
    for key in ("notice", "selected", "seed", "dataset_manifest_sha256", "corpus_hashes",
                "importance", "implementation", "features", "format", "rule_version",
                "python", "versions"):
        reject(json.dumps({k: v for k, v in obj.items() if k != key}).encode())
    deep = [[0, 1, i+1, i+2] if i % 2 == 0 else [0] for i in range(34)] + [[1]]
    for tree in ([[32, 0, 1, 2], [0], [1]], [[0, np.inf, 1, 2], [0], [1]],
                 [[0], [1]], [[0, 0, 0, 1], [1]], [[0, 0, 1, 1], [0]],
                 [[True]], [[-1]], [[np.nan]], [[0]]*4096, deep, [[0, 1]]):
        reject(json.dumps(dict(obj, trees=[tree, *obj["trees"][1:]])).encode())


def test_training_without_test_file(fitted, tmp_path):
    data, model, pin = fitted
    for name in ("train.jsonl", "validation.jsonl", "manifest.json"):
        (tmp_path/name).write_bytes((data/name).read_bytes())
    assert train(tmp_path, tmp_path/"fit")["sha256"] == pin
    np.testing.assert_equal(load(model, pin).fill, np.nanmedian(extract(data, "train").x, axis=0))


def test_label_independence_and_seed_reuse(fitted, monkeypatch):
    data, _, _ = fitted
    runs = list(read_runs(data, "validation"))[:2]
    monkeypatch.setattr("detection_engine.research.read_runs", lambda *_: iter(map(dict, runs)))
    initial = extract(data, "validation")
    for run_data in runs:
        for row in run_data["rows"]:
            row[3] = 1-row[3]
    changed = extract(data, "validation")
    np.testing.assert_equal(changed.y, 1-initial.y)
    np.testing.assert_equal(initial.x, changed.x)
    runs[1]["seed"] = runs[0]["seed"]
    with pytest.raises(ValueError, match="repeated group"):
        extract(data, "validation")
    runs[0]["rows"][0][3] = 2
    with pytest.raises(ValueError, match="binary target"):
        extract(data, "validation")
