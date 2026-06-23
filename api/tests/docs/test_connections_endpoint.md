## `test_connections_endpoint.py`

Source: `api/tests/unit/test_connections_endpoint.py`

### What it tests

**Connections API** router surface:

- **`GET /connections/counts`**: response shape, year/name filter forwarding, invalid year bounds, error mapping (`ConnectionsError` → 500, `InvalidEntityTypeError` → 400, unexpected → 500).
- **`GET /connections/entity`**: validation, limits, sorts, pagination cursors, exception matrix, year bounds, name filters on combined response where applicable.
- **List endpoints**: `/collaborators`, `/publications`, `/organizations`, `/members` — limits, sorts, cursors, year bounds, **name_filter** on collaborators/organizations, parametrized exception matrix.
- **`GET /connections/publication`**: details mapping, DOI validation, 404/422/500, optional/null fields.

### How it is implemented

- Patches driver `startup` / `shutdown`; overrides `get_driver`.
- `_mock_service()` / `_mock_publications_repo()` dependency overrides (`AsyncMock` / `MagicMock`).
- `encode_cursor` / `decode_cursor` from `app.utils.pagination` for cursor shape assertions.
- `TestClient` with `raise_server_exceptions=False` for error response tests.

### Value it adds

- **Locks public API contract** for a high-traffic router: validation, status codes, shapes.
- **Prevents pagination regressions** (over-fetch, cursor payloads per sort mode).
- **Verifies filter and error forwarding** to the service layer.

### Coverage assessment

**Rating: Strong across list/detail/count/entity/highlights endpoints.**

| Endpoint / behavior | Coverage |
|-------------------|----------|
| `/connections/entity`, list endpoints, `/publication` | Strong |
| `/connections/counts` | Good — 200 + filters + error matrix |
| `name_filter` on `/collaborators`, `/organizations` | Good |
| `/connections/highlights` | Good — person/org 200, 400, 500 |
| `title_filter` on `/connections/publications` | Good — forwarded to service |
| Service `get_highlights` logic | [`test_connections_utils.md`](test_connections_utils.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/routers/connections.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestCountsEndpoint` (7): shape, filters, errors, invalid years
- `TestConnectionsEndpoint` (33): entity + lists — validation, pagination, sorts, cursors, exceptions, name/title filters
- `TestHighlightsEndpoint` (4): person/org 200, 400, 500
- `TestPublicationDetailsEndpoint` (9): 200, 404, 422, 500, optional fields

**Total: 53 tests** (including parametrized cases as collected by pytest).

