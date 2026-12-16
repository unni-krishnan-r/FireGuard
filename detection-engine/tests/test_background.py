"""Offline background delivery acceptance. No SDK or sockets needed."""
import json
import threading
import time

import pytest

from detection_engine.contract import Source
from detection_engine.delivery import Ack, MockBackend
from detection_engine.runtime import Config, Input, Runtime
from detection_engine.stream import decode


def config(tmp_path):
    return Config(database=tmp_path / "demo.sqlite", telemetry_every=1, outbox_limit=75000)


def sample(rt, n):
    src = Source("mock-serial:offline", True)
    event, = decode(src, [f"DATA,B1-F1-R1,{n},24.0,56.0,320,1800\n".encode()])
    assert event.reading
    rt.process(Input(src, n * 2.0, event))


def until(worker, condition):
    end = time.monotonic() + 4
    while not condition():
        assert time.monotonic() < end
        worker.poll()
        time.sleep(.005)


def test_slow_receiver_and_shutdown(tmp_path):
    entered, release = threading.Event(), threading.Event()
    threads = []

    class Slow:
        def send(self, msg):
            threads.append(threading.get_ident())
            entered.set()
            release.wait(5)
            return Ack(msg["idempotency_key"], True)

    cfg = config(tmp_path)
    try:
        with Runtime(cfg) as rt:
            worker = rt.start_delivery(Slow, budget=100, shutdown=.03)
            sample(rt, 1)
            assert entered.wait(2)
            for n in range(2, 13):
                sample(rt, n)
            assert rt.counts["processed"] == 12
            assert worker.pending and worker.remaining == 99 and len(threads) == 1
            assert threads[0] != threading.get_ident()
            assert rt.store.counts()["pending"] >= 12
            with pytest.raises(RuntimeError):
                rt.store.deliver(MockBackend())
            before = rt.store.db.execute("SELECT * FROM pending ORDER BY rowid").fetchall()
            start = time.monotonic()
        assert time.monotonic() - start < 1 and worker.thread.is_alive()
        assert rt.store.stats["interrupted"] == 1
    finally:
        release.set()
    worker.thread.join(2)
    assert not worker.thread.is_alive()
    with Runtime(cfg) as rt:
        assert rt.store.db.execute("SELECT * FROM pending ORDER BY rowid").fetchall() == before
        worker = rt.start_delivery(MockBackend, budget=100, rate=100)
        until(worker, lambda: not rt.store.counts()["pending"])
        assert rt.store.stats["acknowledged"] == len(before)


def test_budget_and_restart(tmp_path):
    cfg = config(tmp_path)
    with Runtime(cfg) as rt:
        for i in range(1, 6):
            sample(rt, i)
        count = rt.store.counts()["pending"]
        worker = rt.start_delivery(MockBackend, budget=2, rate=100)
        until(worker, lambda: worker.paused)
        assert worker.paused == "budget_exhausted" and worker.remaining == 0
        worker.resume()
        worker.poll()
        assert rt.store.counts()["pending"] == count - 2
        assert rt.health()["delivery"]["budget_exhausted"] == 1
    with Runtime(cfg) as rt:
        worker = rt.start_delivery(MockBackend, budget=0)
        worker.poll()
        assert worker.paused == "budget_exhausted" and not worker.pending
        assert rt.store.counts()["pending"] == count - 2


@pytest.mark.parametrize("bad", [Ack("wrong", True), None, Ack("wrong", 1)])
def test_invalid_completion_preserves_row(tmp_path, bad):
    class Invalid:
        def send(self, msg):
            return bad

    with Runtime(config(tmp_path)) as rt:
        sample(rt, 1)
        raw = rt.store.db.execute("SELECT id,body,checksum FROM pending").fetchall()
        worker = rt.start_delivery(Invalid, budget=1)
        until(worker, lambda: worker.paused)
        assert rt.store.stats["invalid_acks"] == 1
        assert rt.store.db.execute("SELECT id,body,checksum FROM pending").fetchall() == raw


def test_outage_pauses_without_spending_retries(tmp_path):
    class Broken:
        def send(self, msg):
            raise TimeoutError

    with Runtime(config(tmp_path)) as rt:
        sample(rt, 1)
        worker = rt.start_delivery(Broken, budget=10)
        until(worker, lambda: worker.paused)
        assert worker.paused == "adapter_error"
        for _ in range(20):
            worker.poll()
        assert worker.remaining == 9
        assert rt.store.db.execute("SELECT sum(attempts), sum(dead) FROM pending").fetchone() == (0, 0)


def test_stale_completion_cannot_delete(tmp_path):
    with Runtime(config(tmp_path)) as rt:
        sample(rt, 1)
        row = rt.store.next_delivery(0)
        key = json.loads(row[1])["idempotency_key"]
        rt.store.complete_delivery(row, Ack(key, False), 0)
        assert rt.store.complete_delivery(row, Ack(key, True), 0) == (False, False)
        assert rt.store.stats["stale_results"] == 1
        assert rt.store.counts()["pending"] > 0


@pytest.mark.parametrize("options", [{"budget": -1}, {"budget": 20001}, {"budget": True},
                                      {"budget": 2, "rate": 0}, {"budget": 2, "shutdown": 6}])
def test_limits(tmp_path, options):
    with Runtime(config(tmp_path)) as rt, pytest.raises(ValueError):
        rt.start_delivery(MockBackend, **options)
