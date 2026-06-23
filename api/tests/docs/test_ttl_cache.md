## `test_ttl_cache.py`

Source: `api/tests/unit/utils_tests/test_ttl_cache.py`

### What it tests

Behavior of `app.utils.ttl_cache.TTLCache`:

- **Cache hit**: repeated access returns cached value without recomputation.
- **TTL expiration**: values recompute after `ttl_seconds` elapses.
- **LRU eviction**: when `max_entries` is exceeded, least-recently-used keys are evicted.
- **Cache disabled**: `ttl_seconds == 0` disables caching entirely.
- **Error handling**: exceptions raised by compute functions are not cached.
- **Clear behavior**: `clear()` drops all entries.
- **MRU updates**: hits update the LRU order so recently-read keys aren’t evicted first.

### How it is implemented

- Uses a local counter (`calls`) and closures to assert whether compute functions are invoked.
- Uses `time.sleep()` with a very short TTL for expiration tests.
- Uses small `max_entries` values to force eviction behavior deterministically.

### Value it adds

- **Protects performance features**: caching is a major lever for reducing load on Neo4j/Ollama; these tests keep semantics stable.
- **Prevents subtle correctness bugs**: especially around eviction order and “don’t cache failures”.
- **Ensures predictable opt-out**: TTL=0 behavior is important for debugging and controlled environments.

### Coverage assessment

**Rating: Strong — complete for `TTLCache` public API.**

All documented behaviors are covered, including **max_entries=1** (`test_max_entries_one_evicts_previous`). Embed/HyDE caches use separate logic in [`test_ai_service.md`](test_ai_service.md) and [`test_hyde_and_filters.md`](test_hyde_and_filters.md).

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/ttl_cache.py` | 95.3% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 8 module-level tests: hit, TTL expiry, LRU eviction, TTL=0, errors not cached, clear, max_entries=1, LRU order on hit

**Total: 8 tests.**

