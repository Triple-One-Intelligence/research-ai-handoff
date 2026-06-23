## `test_api_endpoints.py`

Source: `api/tests/unit/test_api_endpoints.py`

### What it tests

- **`GET /health`**: liveness response shape and key fields.
- **`GET /ready`**: readiness behavior for:
  - **degraded** state when dependencies are not reachable (expected in unit tests)
  - **ok** state when Neo4j connectivity + AI service health check succeed
- **`GET /autocomplete`**: request validation, success path, error mapping (400/500/503), and `RuntimeError` → 503 paths.
- **`GET /entity`**: plain-text label for person and organization (200), 404, 503 (`ServiceUnavailable`), 500.
- **`_resolve_organization`** (module helper): UU person → `None`; non-UU with/without `external_organization`.
- **`GET /entity/info`**: query composition (two sequential DB queries) and response shaping for person entities (departments, non-UU without OpenAlex org).

Key code paths exercised:

- FastAPI app wiring in `app.main` (including lifespan-created `app.state.http_client`)
- dependency injection overrides for `get_driver`, `get_session`, and `AutocompleteService`
- exception → HTTP status mapping (400/404/422/500/503)

### How it is implemented

- **App fixture**: patches `startup` / `shutdown`; overrides `get_driver` to `MagicMock()`.
- **Client fixture**: `fastapi.testclient.TestClient`.
- **Autocomplete**: `_mock_autocomplete()` context manager with `side_effect` for exceptions.
- **`/ready` healthy path**: overrides `app.state.http_client` + mock driver with successful `verify_connectivity()`.
- **`/entity` and `/entity/info`**: mock Neo4j session `run()` dispatches on query substring; `get_session` overridden (not only `get_driver`).

### Value it adds

- **Protects HTTP contracts** for operational, search, breadcrumb, and profile endpoints.
- **Guards DI boundaries** and lifespan state (`app.state.http_client`).
- **Runs without Neo4j/Ollama** while covering readiness and enrichment logic.

### Coverage assessment

**Rating: Strong for covered endpoints including readiness edge cases and right-column timing middleware.**

| Area | Coverage |
|------|----------|
| `app.main`: `/health`, `/ready` (degraded + healthy + Neo4j timeout) | Strong |
| `app.main`: `RightColumnTimingMiddleware` | Good — timed vs excluded paths, `/api` prefix strip |
| `app.routers.autocomplete` | Strong — validation, ordering, full exception matrix incl. `RuntimeError` → 503 |
| `app.routers.entity`: `GET /entity` | Good — person/org, 404, 503, 500 |
| `app.routers.entity`: `_resolve_organization` | Good — UU / non-UU branches |
| `app.routers.entity`: `GET /entity/info` | Good — person shaping, multi-dept, non-UU, 404/422/500 |
| Organization `/entity/info` success path | None (422 only for org type) |
| CORS middleware | Indirect (see [`test_integration_api.md`](test_integration_api.md)) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/main.py` | 92.6% |
| `app/routers/autocomplete.py` | 100.0% |
| `app/routers/entity.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestHealthEndpoint` (4): `/health`, `/ready` degraded/healthy, Neo4j timeout
- `TestRightColumnTimingMiddleware` (2): timed paths vs excluded, `/api` prefix
- `TestAutocompleteEndpoint` (13): success, limit, order, validation, 503/400/500 matrix
- `TestGetEntityEndpoint` (7): person/org label, 404, 503, 500
- `TestResolveOrganization` (4): UU / non-UU / empty external org
- `TestEntityInfoEndpoint` (7): departments, multi-dept, non-UU with external org, 404, 422 org, 500

**Total: 37 tests.**

