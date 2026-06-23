## `test_streaming.py`

Source: `api/tests/unit/utils_tests/test_streaming.py`

Production code: `app.utils.streaming` (`iter_sse_payloads`, `stream_llm_response`).

Related docs: [`test_hyde_and_filters.md`](test_hyde_and_filters.md) (HyDE / pipeline tests mock `streaming_chat`), [`test_ai_service.md`](test_ai_service.md) (`streaming_chat` delegation).

### What it tests

Direct unit tests for the LLM SSE streaming layer (no real HTTP to Ollama):

1. **`iter_sse_payloads`** — Parses `StreamingResponse` bodies into `data:` payload strings:
   - multiple events in one chunk
   - bytes chunks decoded as UTF-8
   - trailing buffer without closing `\n\n`
   - non-`data:` lines skipped (`event:`, `id:`)
   - payloads split across upstream chunks
2. **`stream_llm_response`** — Builds the FastAPI `StreamingResponse` consumed by pipelines and `AIService.streaming_chat`:
   - optional `initial_event` (debug), `sources_event`, `entity_mentions_event` frames before tokens
   - token frames from Ollama-style JSON lines
   - `[DONE]` sentinel
   - malformed JSON and empty lines skipped without aborting the stream
   - `httpx.HTTPStatusError` / `httpx.RequestError` → user-facing error SSE + `[DONE]`
   - TFFT budget warning when first token exceeds `TFFT_BUDGET_MS`
   - RAG timing info log when `settings.RAG_TIMING` is true
   - response headers (`text/event-stream`, `X-Accel-Buffering`, `Cache-Control`)

### How it is implemented

- `_FakeStreamCtx` simulates `httpx` `client.stream()` with configurable line iterators.
- `_fake_client` / `_error_client` inject success or connection/HTTP failures.
- `_body_from` drains `StreamingResponse.body_iterator` for frame-level assertions.
- `patch` on `time.perf_counter` and `settings.RAG_TIMING` for deterministic TFFT logging tests.

### Value it adds

- **Exercises the real streaming path** that higher-level tests bypass when `AIService.streaming_chat` or `StreamTwoPhaseLlmResponse` is mocked.
- **Locks the frontend SSE contract**: `sources`, `entity_mentions`, `token`, `error`, and `[DONE]` framing.
- **Prevents silent regressions** in error handling and malformed upstream lines during Ollama upgrades.

### Coverage assessment

**Rating: Strong — full public API of `app.utils.streaming` covered.**

| Area | Coverage |
|------|----------|
| `iter_sse_payloads` | Strong |
| `stream_llm_response` event framing | Strong |
| Token streaming + `[DONE]` | Strong |
| Malformed / empty upstream lines | Strong |
| HTTP / connection errors | Strong |
| TFFT warning / RAG timing log | Good |
| Response headers | Good |
| Two-phase summary (`StreamTwoPhaseLlmResponse`) | In [`test_f_llm.md`](test_f_llm.md) / [`test_pipelines.md`](test_pipelines.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/streaming.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestIterSsePayloads` (5 tests): multiple events, bytes decode, trailing buffer, skip non-data lines, split chunks
- `TestStreamLlmResponse` (12 tests): initial/sources/entity_mentions events, tokens, done, malformed/empty lines, HTTP/request errors, TFFT warning, RAG timing info, headers

**Total: 17 tests.**

