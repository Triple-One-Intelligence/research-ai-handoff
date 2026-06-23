# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Minimal TTL + LRU cache for repository method results.

Used to avoid duplicate Neo4j round-trips in the common "right panel loads entity →
user clicks pipeline" flow, where both consumers ask the same repo method for the
same publications/collaborators within seconds. The cache only remembers results
for the configured TTL so harvester-driven updates are visible within that window.

Thread-safe: Neo4j callers run in asyncio.to_thread worker threads, so a Lock protects
the shared OrderedDict. Values are returned **by reference** — callers that need to
mutate the result in-place must copy it first (e.g. `list(cached)`), or they will
corrupt the cached entry seen by every subsequent hit. Existing callers
(format_people, format_publications, ...) build new lists from the rows, so this is
safe in practice; the contract is documented here so it stays that way.

Ivan's _embed_cache in services.ai is the same pattern; this is the generic version
parameterised by name so the debug sink can attribute hits per cache.
"""

import threading
import time
from collections import OrderedDict
from typing import Any, Callable


class TTLCache:
    def __init__(self, name: str, ttl_seconds: float, max_entries: int):
        self._name = name
        self._ttl = float(ttl_seconds)
        self._max = max_entries
        self._store: OrderedDict[Any, tuple[Any, float]] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self._name

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def get_or_compute(self, key: Any, compute: Callable[[], Any]) -> Any:
        """Return cached value for `key`, otherwise compute once and cache.

        Two callers racing on a miss will both run `compute`; only the first result
        wins the cache slot. This is cheaper than holding the lock across the Neo4j
        round-trip (which would serialise concurrent misses across all callers).
        """
        if self._ttl <= 0:
            return compute()

        now = time.monotonic()
        with self._lock:
            self._evict_expired_unlocked(now)
            hit = self._store.get(key)
            if hit is not None:
                value, expires_at = hit
                if now < expires_at:
                    self._store.move_to_end(key)
                    return value

        value = compute()

        with self._lock:
            # If another coroutine populated the cache while we were computing, prefer
            # the stored value so callers don't see inconsistent snapshots across races.
            existing = self._store.get(key)
            if existing is not None and time.monotonic() < existing[1]:
                return existing[0]
            while len(self._store) >= self._max:
                self._store.popitem(last=False)
            self._store[key] = (value, time.monotonic() + self._ttl)
            self._store.move_to_end(key)
        return value

    def _evict_expired_unlocked(self, now: float) -> None:
        stale = [k for k, (_, exp) in self._store.items() if exp <= now]
        for k in stale:
            del self._store[k]
