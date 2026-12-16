"""Single outstanding delivery. No connection or runtime object enters the worker."""
import json
import logging
import math
import sqlite3
from queue import Empty, Queue
from threading import Event, Thread, get_ident
import time

from .delivery import Ack, encode

LOG = logging.getLogger("fireguard")


def _worker(factory, requests, results, stop):
    adapter = None
    try:
        while not stop.is_set():
            try:
                body = requests.get(timeout=0.05)
            except Empty:
                continue
            if stop.is_set():
                break
            try:
                if adapter is None:
                    adapter = factory()
                ack = adapter.send(json.loads(body))
                status = getattr(adapter, "status", "response")
            except Exception:
                # The receiver may have committed before the connection failed.
                ack, status = None, "adapter_error"
            results.put_nowait((ack, status))
    finally:
        if adapter is not None and hasattr(adapter, "close"):
            adapter.close()


class BackgroundDelivery:
    """Owner polls after checkpoints and during idle time. Budget counts attempts."""
    def __init__(self, store, factory, *, budget, rate=3, shutdown=2.5):
        if store is None or store.failed or store.background_active:
            raise ValueError("an available exclusive store is required")
        if (type(budget) is not int or not 0 <= budget <= 20000
                or type(rate) not in (int, float) or not 0 < rate <= 100
                or type(shutdown) not in (int, float) or not 0 <= shutdown <= 5
                or not math.isfinite(1 / rate)):
            raise ValueError("invalid delivery limits")
        self.store = store
        self.owner = get_ident()
        self.remaining, self.rate, self.shutdown = budget, rate, shutdown
        self.next_start = 0
        self.pending = self.paused = None
        self.priority_only = False
        self.closed = False
        self.requests, self.results = Queue(1), Queue(1)
        self.stop = Event()
        self.thread = Thread(target=_worker, daemon=True, name="outbox-sdk",
                             args=(factory, self.requests, self.results, self.stop))
        self.thread.start()
        store.background_active = True

    def _owner(self):
        if get_ident() != self.owner or self.closed:
            raise RuntimeError("delivery owner unavailable")

    def _pause(self, reason):
        self.paused = reason
        self.store.stats[reason] += 1
        LOG.warning(encode(dict(event="delivery_paused", reason=reason)))

    def resume(self):
        """Retry a suspended service after operator review. Never replenish budget."""
        self._owner()
        if self.remaining:
            self.paused = None
            self.priority_only = False

    def _collect(self):
        if self.pending is None:
            return
        try:
            ack, status = self.results.get_nowait()
        except Empty:
            return
        row = self.pending
        self.pending = None
        if status == "priority_reserve" and self.store.version == 2:
            self.priority_only = True
            self.store.stats[status] += 1
            return
        if status in ("unavailable", "deadline", "quota", "permission", "service",
                      "configuration", "adapter_error", "daily_budget", "budget_storage",
                      "budget_clock", "budget_boundary", "priority_reserve"):
            # Stop a prolonged outage from exhausting the ordinary retry counter.
            # No ACK is applied. A later resume sends exactly the same head.
            self._pause(status)
            return
        self.store.complete_delivery(row, ack, time.time())

    def poll(self):
        self._owner()
        if self.store.failed:
            raise RuntimeError("outbox unavailable")
        try:
            self._poll()
        except (sqlite3.Error, ValueError):
            self._storage_fault()

    def _storage_fault(self):
        if self.store.version != 2:
            raise
        self.store.sync_failure()
        self._pause("sync_storage_error")

    def _poll(self):
        self._collect()
        if self.pending or self.paused:
            return
        if not self.remaining:
            self._pause("budget_exhausted")
            return
        if time.monotonic() < self.next_start:
            return
        row = (self.store.priority_delivery(time.time()) if self.priority_only
               else self.store.next_delivery(time.time()))
        if row:
            self.pending = row
            self.remaining -= 1
            self.next_start = time.monotonic() + 1 / self.rate
            self.requests.put_nowait(row[1])

    def close(self):
        if self.closed:
            return
        self._owner()
        self.stop.set()
        self.thread.join(timeout=self.shutdown)
        try:
            if not self.store.failed:
                try:
                    self._collect()
                except (sqlite3.Error, ValueError):
                    self._storage_fault()
            if self.pending:
                self.store.stats["interrupted"] += 1
                LOG.warning(encode(dict(event="delivery_interrupted")))
        finally:
            self.closed = True
            self.store.background_active = self.thread.is_alive()
