## `test_router_dispatch.py`

Source: `api/tests/unit/pipelines/test_router_dispatch.py`

### What it tests

Router-level dispatch through the pipeline registry:

1. **All `PipelineName` members** — Stub registry; each enum value gets a POST that invokes `pipeline.run()` once (`await_count == len(PipelineName)`).
2. **Missing registry entry** — Empty registry → HTTP 503.
3. **Invalid pipeline name in URL** — Unknown type → 422.
4. **`pipeline.run()` exception** — RuntimeError from fake pipeline → 500.

### How it is implemented

- `app` fixture patches Neo4j lifecycle; overrides `get_driver`.
- `TestClient` with `raise_server_exceptions=False`.
- `patch("app.routers.pipeline.build_registry", ...)` for registry control.
- Loop over `PipelineName` with per-type request bodies (e.g. topic + org for topic experts).

### Value it adds

- **No dead enum members** — new `PipelineName` without registry wiring fails fast.
- **Documents 503 vs 500** for missing registry vs pipeline failure.

### Coverage assessment

**Rating: Good — dispatch matrix and key error paths; body validation mostly in [`test_pipelines.md`](test_pipelines.md).**

| Aspect | Coverage |
|--------|----------|
| Every `PipelineName` dispatched | Complete |
| Missing registry → 503 | Strong |
| Invalid name → 422 | Strong |
| `run()` exception → 500 | Strong |
| FastAPI body validation (missing entity, etc.) | [`test_pipelines.md`](test_pipelines.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/registry.py` | 100.0% |
| `app/routers/pipeline.py` | 89.1% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestPipelineRouterDispatch` (5): all enum members, empty registry 503, partial registry 503, invalid name 422, run exception 500

**Total: 5 tests** (+ parametrized enum loop inside first test).

