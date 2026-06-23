## `test_ai_service.py`

Source: `api/tests/unit/utils_tests/test_ai_service.py`

Related: [`test_hyde_and_filters.md`](test_hyde_and_filters.md) (HyDE / vector retrieval), [`test_streaming.md`](test_streaming.md) (`stream_llm_response`).

### What it tests

The AI service adapter in `app.services.ai` and configuration defaults:

- **Config defaults** (`app.config.settings`): URL from env, model names, numeric defaults, boolean `RAG_TIMING`.
- **`_post()`**: success; `httpx.RequestError` → `AIServiceConnectionError`; `httpx.HTTPStatusError` → `AIServiceResponseError`.
- **`embed()`**: request shape, response validation, cache hit, TTL=0 disable, **LRU eviction** at max entries.
- **`streaming_chat()`**: delegates to `stream_llm_response` with payload, client, and optional `initial_event` / `sources_event`.

### How it is implemented

- `AsyncMock` for `http_client.post`; `patch` on `AIService._post` and `stream_llm_response` where needed.
- `patch.object(settings, ...)` for cache TTL branches.

### Value it adds

- **Stable upstream contracts** for chat/embed endpoints.
- **Classified errors** for readiness and user-facing responses.
- **Cache behavior** avoids redundant embed calls.

### Coverage assessment

**Rating: Good for `_post`, `embed`, and streaming entrypoint — HyDE/vector in other modules.**

| Area | Coverage |
|------|----------|
| `settings` defaults | Good |
| `_post` success/errors | Strong |
| `embed` + embed cache (hit, disable, LRU) | Strong |
| `streaming_chat` delegation | Good |
| `generate_hypothetical_document` | [`test_hyde_and_filters.md`](test_hyde_and_filters.md) |
| `get_similar_publications` | [`test_hyde_and_filters.md`](test_hyde_and_filters.md), [`test_ai_router.md`](test_ai_router.md) |
| `record_debug` embed_cache_hit | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/services/ai.py` | 93.0% |
| `app/config.py` | 95.3% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestConfigDefaults` (7)
- `TestPost` (3 async)
- `TestEmbed` (9 async)
- `TestStreamingChat` (1)

**Total: 20 tests.**

