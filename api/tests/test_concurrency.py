import threading
import time

import pytest

from app.concurrency import Admission, Busy, LockedLRU, SingleFlight, parallel_map, worker_count


def run_threads(n, work, timeout=10):
    threads = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout)
    assert not any(t.is_alive() for t in threads), "deadlock"


def within(seconds, fn):
    box = []
    run_threads(1, lambda _: box.append(fn()), seconds)
    assert box, "worker raised"
    return box[0]


@pytest.mark.parametrize("value,expected", [("3", 3), ("0", 1), ("-2", 1)])
def test_worker_count_from_env(monkeypatch, value, expected):
    monkeypatch.setenv("ANALYSIS_WORKERS", value)
    assert worker_count() == expected


def test_worker_count_ignores_nonsense(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "many")
    assert 1 <= worker_count() <= 4


def test_order_kept(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "4")
    assert parallel_map(lambda i: (time.sleep(0.01 * (5 - i)), i * i)[1], [1, 2, 3, 4]) == [1, 4, 9, 16]


def test_really_runs_side_by_side(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "4")
    gate = threading.Barrier(4)
    assert within(5, lambda: parallel_map(lambda i: (gate.wait(timeout=3), i)[1], range(4))) == [0, 1, 2, 3]


def test_first_error_by_order_after_all_finish(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "4")
    done = []

    def work(i):
        if i == 1:
            time.sleep(0.02)
            raise ValueError("first")
        if i == 2:
            raise KeyError("second")
        time.sleep(0.05)
        done.append(i)

    with pytest.raises(ValueError):
        parallel_map(work, range(4))
    assert sorted(done) == [0, 3]


def test_nested_does_not_deadlock(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "2")
    assert within(5, lambda: parallel_map(lambda i: sum(parallel_map(lambda j: j, range(3))), range(8))) == [3] * 8


def test_single_flight_computes_once():
    flight, calls, results, gate = SingleFlight(), [], [], threading.Barrier(32)

    def compute():
        calls.append(1)
        time.sleep(0.2)
        return object()

    def work(_):
        gate.wait(timeout=5)
        results.append(flight.do("k", compute))

    run_threads(32, work)
    assert len(calls) == 1 and len(results) == 32 and len(set(map(id, results))) == 1


def test_error_reaches_all_and_is_not_kept():
    flight, calls, errors, gate = SingleFlight(), [], [], threading.Barrier(8)

    def explode():
        calls.append(1)
        time.sleep(0.2)
        raise ValueError("boom")

    def work(_):
        gate.wait(timeout=5)
        try:
            flight.do("k", explode)
        except ValueError:
            errors.append(1)

    run_threads(8, work)
    assert len(calls) == 1 and len(errors) == 8
    assert flight.do("k", lambda: "fine") == "fine"


def test_follower_times_out_as_busy():
    flight, release, started, outcome = SingleFlight(), threading.Event(), threading.Event(), []

    def slow():
        started.set()
        release.wait(5)
        return 1

    leader = threading.Thread(target=lambda: flight.do("k", slow), daemon=True)
    leader.start()
    started.wait(2)
    try:
        flight.do("k", slow, wait_s=0.05)
    except Busy:
        outcome.append("busy")
    release.set()
    leader.join(2)
    assert outcome == ["busy"]


def test_admission_busy_then_free():
    admission = Admission(slots=1, wait_s=0.05)
    with pytest.raises(RuntimeError):
        with admission.slot():
            with pytest.raises(Busy):
                with admission.slot():
                    pass
            raise RuntimeError("body fails")
    with admission.slot():
        pass


def test_lru_evicts_oldest():
    lru = LockedLRU(2)
    lru.put("a", 1)
    lru.put("b", 2)
    assert lru.get("a") == 1
    lru.put("c", 3)
    assert lru.get("b") is None and lru.get("a") == 1 and len(lru) == 2


def test_lru_under_threads():
    lru, over = LockedLRU(16), []

    def work(i):
        for n in range(1000):
            lru.put((i, n % 40), n)
            lru.get((i, (n * 7) % 40))
            if len(lru) > 16:
                over.append(len(lru))

    run_threads(8, work)
    assert not over


def test_the_time_limit_reaches_worker_threads_and_ends_with_its_block(monkeypatch):
    from app.concurrency import OutOfTime, check_time, time_limit

    monkeypatch.setenv("ANALYSIS_WORKERS", "4")
    with time_limit(0.0), pytest.raises(OutOfTime):
        parallel_map(lambda _: check_time(), range(8))
    with time_limit(60):
        parallel_map(lambda _: check_time(), range(8))
    parallel_map(lambda _: check_time(), range(8))  # no limit left behind on any worker
