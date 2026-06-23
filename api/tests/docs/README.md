# API test documentation

Each pytest module under `api/tests/` has a matching markdown file here: **what it tests**, **how**, **coverage assessment**, and **test inventory**.

Run unit tests from `api/` (with project dependencies installed):

```bash
pytest tests/unit -q
pytest tests/integration -q   # requires API at API_BASE (default http://localhost:8000)
pytest tests/system -q        # requires SMOKE_BASE / dev stack
```

From the repository root (Podman test image, same as CI):

```bash
make test-unit
```

Each `test_*.md` file lists **Production file coverage** — line coverage for the `app/` modules that doc’s tests target, taken from the full unit suite (`pytest tests/unit --cov=app`).

## Layout

| Directory | Role |
|-----------|------|
| [`tests/unit/`](../unit/) | Fast tests with mocks; bulk of coverage |
| [`tests/unit/pipelines/steps/`](../unit/pipelines/steps/) | OOP pipeline steps A–G |
| [`tests/unit/pipelines/pipelines/`](../unit/pipelines/pipelines/) | End-to-end `build_user_prompt` / `run` per pipeline type |
| [`tests/unit/pipelines/conftest.py`](../unit/pipelines/conftest.py) | Shared pipeline fixtures (not documented separately) |
| [`tests/integration/`](../integration/) | HTTP tests against a running API |
| [`tests/system/`](../system/) | Smoke tests against dev stack / tunnels |

Shared utilities and router tests in [`tests/unit/test_pipelines.py`](../unit/test_pipelines.py) are documented in [test_pipelines.md](test_pipelines.md).

## Test module index

| Test module | Doc | Scope |
|-------------|-----|--------|
| `unit/test_api_endpoints.py` | [test_api_endpoints.md](test_api_endpoints.md) | `/health`, `/ready`, `/autocomplete`, `/entity`, `/entity/info` |
| `unit/test_connections_endpoint.py` | [test_connections_endpoint.md](test_connections_endpoint.md) | Connections router HTTP |
| `unit/test_pipelines.py` | [test_pipelines.md](test_pipelines.md) | Budget, formatting, pipeline router, two-phase stream |
| `unit/test_hyde_and_filters.py` | [test_hyde_and_filters.md](test_hyde_and_filters.md) | HyDE, vector retrieval, debug sink, cache |
| `unit/test_prompts.py` | [test_prompts.md](test_prompts.md) | Prompt enums and template parity |
| `unit/test_ai_router.py` | [test_ai_router.md](test_ai_router.md) | EntityRef + vector scoping smoke |
| `unit/utils_tests/test_ai_service.py` | [test_ai_service.md](test_ai_service.md) | `_post`, `embed`, `streaming_chat` |
| `unit/utils_tests/test_streaming.py` | [test_streaming.md](test_streaming.md) | SSE streaming utilities |
| `unit/utils_tests/test_autocomplete_service.py` | [test_autocomplete_service.md](test_autocomplete_service.md) | Autocomplete service |
| `unit/utils_tests/test_connections_utils.py` | [test_connections_utils.md](test_connections_utils.md) | Connections service |
| `unit/utils_tests/test_formatters.py` | [test_formatters.md](test_formatters.md) | Row → schema formatters |
| `unit/utils_tests/test_lucene.py` | [test_lucene.md](test_lucene.md) | Lucene query helpers |
| `unit/utils_tests/test_pagination.py` | [test_pagination.md](test_pagination.md) | Cursor encode/decode |
| `unit/utils_tests/test_ttl_cache.py` | [test_ttl_cache.md](test_ttl_cache.md) | TTL LRU cache |
| `unit/utils_tests/test_topic_keyword.py` | [test_topic_keyword.md](test_topic_keyword.md) | Topic preprocessing |
| `unit/utils_tests/test_topic_experts_utils.py` | [test_topic_experts_utils.md](test_topic_experts_utils.md) | Topic-experts helpers |
| `unit/utils_tests/test_driver.py` | [test_driver.md](test_driver.md) | Neo4j driver lifecycle |
| `unit/utils_tests/test_schemas.py` | [test_schemas.md](test_schemas.md) | Pydantic schema models |
| `unit/repositories_tests/test_repositories.py` | [test_repositories.md](test_repositories.md) | Repository contracts |
| `unit/repositories_tests/test_queries.py` | [test_queries.md](test_queries.md) | Cypher query builders |
| `unit/scripts_tests/test_enrich.py` | [test_enrich.md](test_enrich.md) | Enrichment scripts |
| `unit/pipelines/steps/test_a_publications.py` | [test_a_publications.md](test_a_publications.md) | Step A |
| `unit/pipelines/steps/test_b_graph.py` | [test_b_graph.md](test_b_graph.md) | Step B |
| `unit/pipelines/steps/test_c_retrieval.py` | [test_c_retrieval.md](test_c_retrieval.md) | Step C |
| `unit/pipelines/steps/test_d_budget.py` | [test_d_budget.md](test_d_budget.md) | Step D |
| `unit/pipelines/steps/test_e_prompt.py` | [test_e_prompt.md](test_e_prompt.md) | Step E |
| `unit/pipelines/steps/test_f_llm.py` | [test_f_llm.md](test_f_llm.md) | Step F |
| `unit/pipelines/steps/test_g_topic.py` | [test_g_topic.md](test_g_topic.md) | Step G |
| `unit/pipelines/pipelines/test_ranked_pipelines.py` | [test_ranked_pipelines.md](test_ranked_pipelines.md) | Ranked-list pipelines |
| `unit/pipelines/pipelines/test_recent_pipelines.py` | [test_recent_pipelines.md](test_recent_pipelines.md) | Recent publications pipelines |
| `unit/pipelines/pipelines/test_layman_and_cv.py` | [test_layman_and_cv.md](test_layman_and_cv.md) | Layman summary + NWO CV |
| `unit/pipelines/pipelines/test_topic_mining_pipelines.py` | [test_topic_mining_pipelines.md](test_topic_mining_pipelines.md) | Topic-mining pipelines |
| `unit/pipelines/pipelines/test_topic_experts_pipeline.py` | [test_topic_experts_pipeline.md](test_topic_experts_pipeline.md) | Topic experts SSE |
| `unit/pipelines/test_router_dispatch.py` | [test_router_dispatch.md](test_router_dispatch.md) | Pipeline registry dispatch |
| `unit/pipelines/test_evidence_sources.py` | [test_evidence_sources.md](test_evidence_sources.md) | Source dict from vector hits |
| `unit/pipelines/test_topic_wide_pool_filter.py` | [test_topic_wide_pool_filter.md](test_topic_wide_pool_filter.md) | Wide pool + G1 filter |
| `integration/test_integration_api.py` | [test_integration_api.md](test_integration_api.md) | Live API HTTP |
| `system/test_smoke.py` | [test_smoke.md](test_smoke.md) | Dev stack smoke |

**38** documented test modules, **38** doc files (1:1), plus companion modules `test_cypher.py` / `test_pipeline_instrumentation.py` covered under [test_repositories.md](test_repositories.md) and [test_hyde_and_filters.md](test_hyde_and_filters.md). The unit suite currently collects **874** pytest items. Count with:

```bash
cd api && python -m pytest tests/unit --collect-only -q | tail -1
```
