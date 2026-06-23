## `test_smoke.py`

Source: `api/tests/system/test_smoke.py`

### What it tests

These are **system smoke tests** for a running “full-ish” stack behind the dev proxy:

- **Port availability checks**:
  - Caddy on port 3000 must be open (hard fail if not)
  - Neo4j Bolt (7687) is optional: skipped if tunnel/port isn’t open
  - Ollama (11434) is optional: skipped if tunnel/port isn’t open
- **Frontend + proxy routing**:
  - `GET /` returns HTML (validates frontend serving via Caddy)
- **API via proxy**:
  - `GET /api/health` returns expected JSON shape and service name
  - `GET /api/autocomplete` returns 200 or 503; validates shape on 200
  - `GET /api/connections/entity` validates end-to-end path and either:
    - returns 200 with expected shape, or
    - skips with actionable message when the backend returns 500 (e.g. invalid graph fixture id)
- **Direct Ollama reachability**:
  - `GET http://127.0.0.1:11434/api/tags` returns models (when port open)
- **Direct Neo4j reachability**:
  - verifies Bolt connectivity using `neo4j.GraphDatabase.driver(...)`
  - treats some auth failures as non-fatal (focus is “service reachable”)

### How it is implemented

- Uses `socket.create_connection` to test ports across localhost IPv4/IPv6 loopback candidates.
- Uses `httpx.Client` for HTTP calls, with short timeouts and redirects enabled.
- Uses environment variables to tune runtime behavior:
  - `SMOKE_CONNECTIONS_ENTITY_ID` selects a person-root `value` that should exist in Neo4j for strict 200.
  - `REMOTE_NEO4J_URL` may be set; otherwise a local tunnel default is used.
- Uses `pytest.skip` strategically so missing tunnels don’t fail the whole suite.

### Value it adds

- **Fast “is the environment up?” signal**: catches missing proxy, broken routing, and missing tunnels quickly.
- **Validates real deployment topology**: frontend → Caddy → API → dependencies, which unit tests can’t cover.
- **Improves operability**: skip messages guide developers to set the right env vars and start the right services.

### Coverage assessment

**Rating: Good for dev-stack wiring — narrow by design (smoke, not exhaustive).**

Exercises **Caddy on :3000** → frontend + `/api/*` proxy. Complements integration tests that hit **:8000** directly.

| Check | Coverage |
|-------|----------|
| Ports 3000 / 7687 / 11434 | Good |
| Frontend HTML | Good |
| API health + autocomplete + connections | Moderate |
| `/api/ready` | Good (via Caddy) |
| `/api/entity/info` | Good when `SMOKE_CONNECTIONS_ENTITY_ID` set |
| Pipeline SSE | **No** |
| Legacy enrich jobs | No |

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

- `TestPorts` (3), `TestApp` (6) — includes `test_layman_pipeline_sse`, `TestOllama` (1), `TestNeo4j` (1)

**Total: 11 tests** (skip when ports / Ollama / Neo4j unavailable).

