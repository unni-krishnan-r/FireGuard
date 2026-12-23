"""One SDK call at a time. No SQLite connection or runtime object enters the worker."""
from collections import deque
import json
import logging
import math
import sqlite3
from queue import Empty, Queue
from threading import Event, Thread, get_ident
import time

from .delivery import Ack, encode
from .outbox_v2 import ContinuityStore, PREFETCH

LOG = logging.getLogger("fireguard")


HOLDS = {"unavailable", "deadline", "quota", "permission", "service",
         "configuration", "adapter_error", "daily_budget", "budget_storage",
         "budget_clock", "budget_boundary", "priority_reserve"}


def _worker(factory, requests, results, stop, interval):
    adapter = None
    earliest = 0.
    try:
        while not stop.is_set():
            try:
                batch = requests.get(timeout=0.05)
            except Empty:
                continue
            for i, (key, body) in enumerate(batch):
                while (wait := earliest - time.monotonic()) > 0:
                    if stop.wait(min(wait, 1.)):
                        return
                if stop.is_set():
                    return
                try:
                    if adapter is None:
                        adapter = factory()
                    if stop.is_set():
                        return
                    message = json.loads(body)
                    earliest = time.monotonic() + interval
                    ack = adapter.send(message)
                    status = getattr(adapter, "status", "response")
                    if type(status) is not str:
                        status = "adapter_error"
                except Exception:
                    ack, status = None, "adapter_error"
                # Never chain through an ambiguous, failed or mismatched ACK.
                last = (i+1 == len(batch) or status in HOLDS or
                        not isinstance(ack, Ack) or type(ack.key) is not str or ack.key != key or
                        ack.accepted is not True or type(ack.retryable) is not bool)
                results.put_nowait((ack, status, last))
                if last:
                    break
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
        self.started = time.monotonic()
        self.completed = 0
        # The FG3 checkpoint inherits v2 dispatch with a different schema version.
        self.continuity = isinstance(store, ContinuityStore)
        self.window = min(PREFETCH, math.ceil(rate)) if self.continuity else 1
        self._pending = deque()
        self.paused = None
        self.priority_only = False
        self.closed = False
        self.requests, self.results = Queue(1), Queue(self.window)
        self.stop = Event()
        self.thread = Thread(target=_worker, daemon=True, name="outbox-sdk",
                             args=(factory, self.requests, self.results, self.stop, 1/rate))
        self.thread.start()
        store.background_active = True

    @property
    def pending(self):
        return self._pending[0] if self._pending else None

    def progress(self):
        elapsed = time.monotonic() - self.started
        return dict(limit_per_s=self.rate, reserved_rows=len(self._pending),
                    worker_allowance=self.remaining, priority_only=self.priority_only,
                    paused=self.paused, acknowledged=self.completed,
                    mean_ack_s=round(self.completed / elapsed, 3) if elapsed > 0 else 0.)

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
        if getattr(self.store, "sync_error", False):
            raise RuntimeError("verified checkpoint reopen required")
        if self.remaining:
            self.paused = None
            self.priority_only = False

    def _collect(self):
        while self._pending:
            try:
                ack, status, last = self.results.get_nowait()
            except Empty:
                return
            row = self._pending.popleft()
            if last:
                # Release unsent lookahead only. No shared ledger charge is refunded.
                self.remaining += len(self._pending)
                self._pending.clear()
            if self.continuity:
                self.store.stats["attempts"] += 1
                if row[3]:
                    self.store.stats["retries"] += 1
            if status == "priority_reserve" and self.continuity:
                self.priority_only = True
                self.store.stats[status] += 1
                return
            if status in HOLDS:
                self._pause(status)
                return
            accepted, _ = self.store.complete_delivery(row, ack, time.time())
            self.completed += int(accepted)

    def poll(self):
        self._owner()
        if self.store.failed:
            raise RuntimeError("outbox unavailable")
        try:
            self._poll()
        except (sqlite3.Error, ValueError):
            self._storage_fault()

    def _storage_fault(self):
        if not self.continuity:
            raise
        self.stop.set()
        self.store.sync_failure()
        self._pause("sync_storage_error")

    def _poll(self):
        if getattr(self.store, "sync_error", False):
            return
        self._collect()
        if self.pending or self.paused:
            return
        if not self.remaining:
            self._pause("budget_exhausted")
            return
        if self.continuity:
            rows = self.store.dispatch_batch(time.time(), min(self.window, self.remaining),
                                             self.priority_only)
        else:
            row = self.store.next_delivery(time.time())
            rows = (row,) if row else ()
        if rows:
            self._pending.extend(rows)
            self.remaining -= len(rows)
            self.requests.put_nowait(tuple((row[0], row[1]) for row in rows))

    def close(self):
        if self.closed:
            return
        self._owner()
        self.stop.set()
        self.thread.join(timeout=self.shutdown)
        try:
            if not self.store.failed and not getattr(self.store, "sync_error", False):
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
