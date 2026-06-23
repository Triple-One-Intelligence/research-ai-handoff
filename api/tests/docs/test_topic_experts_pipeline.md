## `test_topic_experts_pipeline.py`

Source: `api/tests/unit/pipelines/pipelines/test_topic_experts_pipeline.py`

### What it tests

SSE stream framing for `TopicExpertsPipeline` (custom `run()`, not standard two-phase LLM):

1. **Happy path** (`test_topic_experts_happy_path_with_experts_found`):
   - Vector hits + org topic-expert edges → non-empty `sources`, `entity_mentions`, prose `token`
   - No legacy `topic_experts` frame in stream
   - Ends with `[DONE]`
2. **Empty vector path** (`test_topic_experts_stream_emits_sources_entity_mentions_token_then_done`):
   - `sources: []`, `entity_mentions: []`, fallback prose `token`, `[DONE]`
   - Topic with surrounding whitespace (implicit normalization via pipeline)

Uses **organization** entity in both tests.

### How it is implemented

- Mocks `ConnectionsRepository`, `PublicationsRepository`, `AIService`.
- Calls `pipeline.run(request, state)` and drains `StreamingResponse.body_iterator`.
- Parses `data:` JSON lines for `sources`, `entity_mentions`, `token`.

### Value it adds

- **Locks non-standard SSE contract** used by the topic-experts UI (structured frames vs raw LLM tokens).
- **Covers success and empty-vector degradation** without hitting Neo4j or Ollama.

### Coverage assessment

**Rating: Strong for org-only pipeline contract; person rejected at router.**

| Scenario | Coverage |
|----------|----------|
| Org + vector hits → sources/mentions/token | Strong |
| Org + no vector hits → empty frames + fallback prose | Strong |
| Person entity on `POST /pipeline/topicexperts` | HTTP 400 — [`test_pipelines.md`](test_pipelines.md) `test_topic_experts_for_person_returns_400` |
| Preprocessed topic passed to vector search | Good |
| `topic_experts` frame when experts found | None (by design: stream uses sources/mentions/token) |
| Prose utilities / aggregation | [`test_topic_experts_utils.md`](test_topic_experts_utils.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/pipelines/topic_experts.py` | 88.6% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `test_topic_experts_happy_path_with_experts_found` (async)
- `test_topic_experts_stream_emits_sources_entity_mentions_token_then_done` (async)
- `test_preprocessed_topic_passed_to_similar_publications` (async)

**Total: 3 tests.**

