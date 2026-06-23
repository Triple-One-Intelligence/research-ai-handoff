## `test_driver.py`

Source: `api/tests/unit/utils_tests/test_driver.py`

### What it tests

The Neo4j driver bootstrap layer in `app.repositories.driver`:

- **Input validation**:
  - `validate_index()` accepts safe index names and rejects unsafe/invalid ones.
  - `validate_property_name()` rejects unsafe property names.
- **Driver lifecycle**:
  - `get_driver()` raises if `_driver` is uninitialized; returns driver when initialized.
  - `shutdown()` closes driver and clears `_driver`; is a no-op if already `None`.
- **Connection setup**:
  - `connect_to_database()`:
    - calls `GraphDatabase.driver(...)`
    - verifies connectivity
    - retries on failure and eventually raises after max retries
- **Startup orchestration**:
  - `startup()` calls connect + index ensuring functions:
    - `ensure_property_indexes`
    - `ensure_fulltext_indexes`
    - `ensure_vector_index` (uses `settings.EMBED_DIMENSIONS`)
  - ensures driver is closed on failures when appropriate
- **Index ensuring**:
  - `ensure_fulltext_indexes()` is idempotent and runs `CALL db.awaitIndexes()`
  - `ensure_property_indexes()` creates all configured indexes and awaits once
  - `ensure_vector_index()`:
    - creates when missing
    - skips when dimensions match
    - drops/recreates when dimensions mismatch

### How it is implemented

- Uses `unittest.mock.patch` to isolate external modules:
  - patches `GraphDatabase` and `time.sleep` for retry logic
  - patches ensure-* functions for startup orchestration tests
- Uses `MagicMock` driver/session/return objects to emulate Neo4j driver API.
- Temporarily replaces module-level `_driver` and restores it afterward for isolation.

### Value it adds

- **Prevents dangerous injection bugs**: index/property validation tests reduce risk of malformed Cypher or accidental unsafe strings.
- **Hardens boot-time reliability**: retries and connectivity verification are critical in containerized/dev environments.
- **Protects schema/index maintenance**: index ensuring logic is easy to regress; these tests lock down idempotence and expected Cypher sequences.

### Coverage assessment

**Rating: Strong for driver lifecycle and index management.**

| Area | Coverage |
|------|----------|
| `validate_index` / `validate_property_name` | Strong |
| `connect_to_database` retry | Good |
| `startup` / `shutdown` | Good |
| `ensure_*_indexes` | Good (statement counts and idempotence) |
| `get_session` dependency generator | Good — yields session and closes on generator exit |
| `SessionDep` typing | N/A — type alias only |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/repositories/driver.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestValidateIndex` (4), `TestGetDriver` (2), `TestShutdown` (2)
- `TestConnectToDatabase` (4): incl. closes driver on failed attempts
- `TestStartup` (5)
- `TestEnsureFulltextIndexes` (2), `TestValidatePropertyName` (2)
- `TestEnsurePropertyIndexes` (2), `TestEnsureVectorIndex` (5): incl. malformed SHOW `options`

**Total: ~28 tests.**

