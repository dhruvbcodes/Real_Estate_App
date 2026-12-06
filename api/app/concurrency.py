"""Threads, locks, cache and admission.

Rule for this module: no lock is held while running caller code or while taking another lock.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from typing import Any, TypeVar

T = TypeVar("T")
MAX_DEFAULT_WORKERS = 4


class Busy(Exception):
    pass


class OutOfTime(Exception):
    pass


_deadline: ContextVar[float | None] = ContextVar("deadline", default=None)


@contextmanager
def time_limit(seconds: float):
    """Work in this block, here or in parallel_map, is given up at its next check once the time has passed."""
    token = _deadline.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def check_time() -> None:
    """Called inside long loops. A limit decides only whether there is an answer, never what it is."""
    limit = _deadline.get()
    if limit is not None and time.monotonic() > limit:
        raise OutOfTime


def worker_count() -> int:
    try:
        return max(1, int(os.environ["ANALYSIS_WORKERS"]))
    except (KeyError, ValueError):
        return max(1, min(MAX_DEFAULT_WORKERS, os.cpu_count() or 1))


_pools: dict[int, ThreadPoolExecutor] = {}
_pools_lock = threading.Lock()
_inside = threading.local()


def _pool(size: int) -> ThreadPoolExecutor:
    with _pools_lock:
        if size not in _pools:
            _pools[size] = ThreadPoolExecutor(size, thread_name_prefix="analysis")
        return _pools[size]


def parallel_map(fn: Callable[[Any], T], items: Iterable[Any]) -> list[T]:
    """Run fn over items on the shared pool; results come back in input order.

    A call made from inside a pool worker runs inline, so a worker never waits on the pool
    and the pool cannot deadlock.
    """
    items = list(items)
    size = worker_count()
    if size <= 1 or len(items) <= 1 or getattr(_inside, "worker", False):
        return [fn(i) for i in items]

    def run(item):
        _inside.worker = True
        try:
            return fn(item)
        finally:
            _inside.worker = False

    pool = _pool(size)
    futures = [pool.submit(copy_context().run, run, i) for i in items]  # the time limit goes along
    wait(futures)
    return [f.result() for f in futures]


class LockedLRU:
    def __init__(self, maxsize: int = 128):
        self._maxsize = maxsize
        self._items: OrderedDict[Hashable, Any] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable):
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key]

    def put(self, key: Hashable, value) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._maxsize:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class SingleFlight:
    """Identical requests in flight share one computation, including its failure."""

    def __init__(self):
        self._calls: dict[Hashable, Future] = {}
        self._lock = threading.Lock()

    def do(self, key: Hashable, fn: Callable[[], T], wait_s: float = 25.0) -> T:
        with self._lock:
            call = self._calls.get(key)
            leader = call is None
            if leader:
                call = self._calls[key] = Future()
        if not leader:
            try:
                return call.result(timeout=wait_s)
            except TimeoutError:
                if call.done():
                    raise
                raise Busy("The same analysis is still running.") from None
        try:
            result = fn()
        except BaseException as error:
            self._forget(key)
            call.set_exception(error)
            raise
        self._forget(key)
        call.set_result(result)
        return result

    def _forget(self, key: Hashable) -> None:
        with self._lock:
            self._calls.pop(key, None)


class Admission:
    """At most `slots` analyses at once."""

    def __init__(self, slots: int, wait_s: float):
        self._slots = threading.BoundedSemaphore(slots)
        self._wait_s = wait_s

    @contextmanager
    def slot(self):
        if not self._slots.acquire(timeout=self._wait_s):
            raise Busy("The server is busy.")
        try:
            yield
        finally:
            self._slots.release()
