## `test_hyde_and_filters.py`

Source: `api/tests/unit/test_hyde_and_filters.py`

### What it tests

This module validates the **HyDE + vector-search retrieval strategy** and the **pipeline debug plumbing**:

- **`AIService.generate_hypothetical_document()`**:
  - normal HyDE generation success path
  - prompt fallback behavior on empty upstream content or upstream connection errors
  - correct injection and truncation \(top-5\) of `context_titles` into the system prompt
  - selection of the HyDE model via `hyde_model()`
- **`AIService.get_similar_publications()`**:
  - year-range filtering \(including "missing year excluded when filter active"\)
  - HyDE passthrough when `hyde_text` is provided
  - similarity threshold behavior to drop low scores
  - overfetch behavior when year filtering is active \(uses `VECTOR_SEARCH_MULTIPLIER`\)
  - raw prompt embedding when no HyDE is requested
- **Schema acceptance**:
  - `PipelineRequest` accepts `publication_year_from`, `publication_year_to`, and optional `topic`
- **Pipeline debug sink** (`app.services.pipeline_instrumentation`):
  - `record_debug()` is a safe no-op when no sink is set
  - `set_debug_sink()` / `reset_debug_sink()` scope debug values via a `ContextVar`
- **`LaymanSummaryPipeline.build_user_prompt()` retrieval branching**:
  - "graph_first" path when publication count is at/below threshold (populates `state.debug`)
  - "vector_hyde" path when above threshold, including correct argument threading (year filters, hyde_text, context_titles)
- **Router debug SSE gating**:
  - `/pipeline/laymansummary` emits an initial debug event only when `settings.PIPELINE_DEBUG` is true
  - layman instruction text appears in the LLM user message
- **HyDE output caching**:
  - hit/miss behavior across prompts, languages, entities
  - cache disable behavior when `HYDE_CACHE_TTL_SECONDS == 0`
  - "failed generation is not cached" to avoid poisoning cache with prompt fallbacks

### How it is implemented

- Uses `pytest.mark.asyncio` heavily to exercise async service methods without real I/O.
- Provides an **autouse fixture** to clear module-level embed/HyDE caches before/after each test to avoid order-dependence.
- Patches `AIService._post` and `AIService.embed` with `AsyncMock` to control upstream behavior.
- Instantiates `LaymanSummaryPipeline` directly with mock `ConnectionsRepository`, `PublicationsRepository`, and `AIService` to test retrieval branching in isolation.
- For router tests:
  - constructs a FastAPI app and overrides `ConnectionsRepository`, `PublicationsRepository`, `AIService` dependencies directly
  - patches `settings.PIPELINE_DEBUG` to validate the gated debug event behavior
  - captures the `initial_event` passed to `streaming_chat()` to assert payload shape and contents

### Value it adds

- **Prevents retrieval-quality regressions**: keeps year filtering, HyDE usage, and similarity threshold semantics stable.
- **Protects performance assumptions**: overfetching is intentional when filters are active; tests ensure it remains in place.
- **Maintains debuggability**: validates end-to-end debug event wiring from pipeline state → ContextVar sink → router SSE.
- **Hardens caching correctness**: ensures cache keys and invalidation rules don't accidentally serve stale or fallback outputs.

### Coverage assessment

**Rating: Strong for HyDE + layman-summary retrieval — among the best service-level suites.**

| Area | Coverage |
|------|----------|
| `generate_hypothetical_document` | Strong |
| `get_similar_publications` filters / HyDE passthrough | Strong |
| HyDE cache semantics | Strong |
| `LaymanSummaryPipeline` retrieval branching | Good (graph vs vector) |
| Pipeline router debug SSE | Good |
| `app.utils.streaming` (`stream_llm_response`, `sources_event`, etc.) | Strong — see [`test_streaming.md`](test_streaming.md) |
| Pipeline router registry/run errors | Good — 503 missing registry, 500 run without path leak |
| Layman `topic` relevance hint in prompt | Good |
| `POST /pipeline/recentpublications` with `topic` | Good — HTTP smoke with mocked vector path |
| Pipeline router 502/503 per AIService exception type | None (router maps most run failures to 500) |
| `record_timing` / debug `timings` bucket | Good — `test_pipeline_instrumentation.py` |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/services/ai.py` | 93.0% |
| `app/services/pipeline_instrumentation.py` | 100.0% |
| `app/pipelines/pipelines/layman.py` | 100.0% |
| `app/routers/pipeline.py` | 89.1% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestGenerateHypotheticalDocument` (7)
- `TestGetSimilarPublications` (8)
- `TestPipelineRequestSchema` (2)
- `TestDebugSink` (3)
- `TestLaymanSummaryPipelineDebug` (2)
- `TestPipelineDebugSSE` (3)
- `TestPipelineRouterErrors` (2): registry 503, run 500 without internals
- `TestRecentPublicationsHttpWithTopic` (1): topic on `recentpublications` route
- `TestLaymanTopicHint` (1): topic relevance hint in user prompt
- `TestHydeCache` (8)

Companion: [`test_pipeline_instrumentation.py`](../unit/utils_tests/test_pipeline_instrumentation.py) (3) — `record_timing` / `record_debug` sink behaviour.

**Total: 37 tests** (+ 3 in instrumentation companion).

