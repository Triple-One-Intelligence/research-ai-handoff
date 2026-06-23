## `test_integration_api.py`

Source: `api/tests/integration/test_integration_api.py`

### What it tests

These are **integration tests** that hit a running API process over HTTP (via `httpx.Client`).

- **Health endpoint**:
  - `GET /health` returns JSON with expected keys
  - `time` field is reasonably close to current time (within a tolerance)
- **Autocomplete endpoint**:
  - valid query returns a `suggestions` list
  - short queries return 400 (unless API returns 503 due to missing Neo4j, in which case the test skips)
  - `limit` is respected
  - returned suggestions include required fields for each type
  - special-character queries don’t crash the service
  - invalid/missing parameters yield 422s
- **Connections endpoint**:
  - `GET /connections/entity` returns either 200 or 500 (depending on graph availability), and validates shape on 200
  - invalid entity types yield 422 (request validation)
- **CORS behavior**:
  - app origin is allowed
  - unknown origins are not reflected as allowed origins

### How it is implemented

- Uses a module-global `httpx.Client` with redirects enabled.
- Uses `API_BASE` from env (default `http://localhost:8000`).
- Applies a `skipif` marker based on `_dev_api_running()` so the suite is self-skipping when the API isn’t started.
- Within tests, selectively `pytest.skip(...)` when the API returns 503 because Neo4j isn’t reachable (integration environment not fully ready).

### Value it adds

- **Catches wiring issues** that unit tests can’t: deployment config, middleware, serialization, and full request validation path.
- **Validates real network behavior**: headers, redirects, and CORS are best tested end-to-end.
- **Provides fast smoke-level confidence** for developers running `make dev` without requiring the full system smoke suite.

### Coverage assessment

**Rating: Moderate breadth, environment-dependent — not a substitute for unit tests.**

Runs only when `API_BASE` (default `http://localhost:8000`) is reachable. Many tests **skip** on 503 when Neo4j is down, so pass rate depends on environment.

| Area | Covered when stack up | Not covered |
|------|----------------------|-------------|
| `/health` | Yes | — |
| `/autocomplete` | Partial | Pipeline, connections detail, entity |
| `/connections/entity` | Shape only (may 500) | Pagination, filters, highlights |
| CORS | Yes | — |
| `/ready` | Yes (skips when API down) | — |
| `/pipeline/laymansummary` | Minimal SSE smoke (skips on 503/500) | Other pipeline types |
| `/entity/info` | Yes when `INTEGRATION_ENTITY_ID` set | — |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/main.py` | 92.6% |
| `app/routers/autocomplete.py` | 100.0% |
| `app/routers/connections.py` | 100.0% |
| `app/routers/entity.py` | 100.0% |
| `app/routers/pipeline.py` | 89.1% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestHealthIntegration` (2), `TestAutocompleteIntegration` (8)
- `TestConnectionsIntegration` (2), `TestCORSIntegration` (2)
- `TestReadyIntegration` (1), `TestEntityInfoIntegration` (1), `TestPipelineIntegration` (1)

**Total: 17 tests.** Set `API_BASE` (default `http://localhost:8000`) and optional `INTEGRATION_ENTITY_ID` for entity/pipeline tests.

