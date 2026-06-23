# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import time

import pytest

from app.utils.ttl_cache import TTLCache


def test_cache_hit_returns_cached_value_without_recomputing():
    cache = TTLCache(name="test", ttl_seconds=60, max_entries=10)
    calls = 0

    def compute():
        nonlocal calls
        calls += 1
        return ["row1"]

    assert cache.get_or_compute("k1", compute) == ["row1"]
    assert cache.get_or_compute("k1", compute) == ["row1"]
    assert calls == 1


def test_cache_expires_after_ttl_and_recomputes():
    cache = TTLCache(name="test", ttl_seconds=0.05, max_entries=10)
    cache.get_or_compute("k1", lambda: "v1")
    time.sleep(0.06)
    assert cache.get_or_compute("k1", lambda: "v2") == "v2"


def test_cache_evicts_lru_when_full():
    cache = TTLCache(name="test", ttl_seconds=60, max_entries=2)
    cache.get_or_compute("k1", lambda: "v1")
    cache.get_or_compute("k2", lambda: "v2")
    cache.get_or_compute("k3", lambda: "v3")  # k1 is now LRU; eviction happens on next insert

    calls = 0

    def compute_k1():
        nonlocal calls
        calls += 1
        return "recomputed"

    cache.get_or_compute("k1", compute_k1)
    assert calls == 1


def test_cache_disabled_when_ttl_zero():
    cache = TTLCache(name="test", ttl_seconds=0, max_entries=10)
    calls = 0

    def compute():
        nonlocal calls
        calls += 1
        return "val"

    cache.get_or_compute("k1", compute)
    cache.get_or_compute("k1", compute)
    assert calls == 2


def test_compute_error_is_not_cached():
    cache = TTLCache(name="test", ttl_seconds=60, max_entries=10)

    def boom():
        raise ValueError("compute failed")

    with pytest.raises(ValueError):
        cache.get_or_compute("k1", boom)
    assert cache.get_or_compute("k1", lambda: "recovered") == "recovered"


def test_clear_drops_all_entries():
    cache = TTLCache(name="test", ttl_seconds=60, max_entries=10)
    cache.get_or_compute("k1", lambda: "v1")
    cache.clear()

    calls = 0

    def compute():
        nonlocal calls
        calls += 1
        return "after-clear"

    cache.get_or_compute("k1", compute)
    assert calls == 1


def test_lru_order_updates_on_hit():
    # Hits move the key to the most-recently-used end, so a long-idle key
    # gets evicted before a recently-read one even if it was inserted later.
    cache = TTLCache(name="test", ttl_seconds=60, max_entries=2)
    cache.get_or_compute("k1", lambda: "v1")
    cache.get_or_compute("k2", lambda: "v2")
    cache.get_or_compute("k1", lambda: "should-not-run")  # touch k1 → k2 becomes LRU
    cache.get_or_compute("k3", lambda: "v3")  # evicts k2

    calls = 0

    def compute_k2():
        nonlocal calls
        calls += 1
        return "recomputed-k2"

    cache.get_or_compute("k2", compute_k2)
    assert calls == 1
