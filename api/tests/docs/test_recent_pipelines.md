## `test_recent_pipelines.py`

Source: `api/tests/unit/pipelines/pipelines/test_recent_pipelines.py`

### What it tests

End-to-end `build_user_prompt` tests for the recent-publications pipeline variants:

#### `RecentPublicationsPipeline` (no topic)

- Returns publications in order with correct Document block formatting.
- Sets `retrieval_strategy` to `graph_recent` in debug state.
- Never calls HyDE (recent pipeline uses chronological ordering, not semantic).
- Deduplicates near-duplicate titles (case-insensitive) → only one Document block remains.

#### `RecentPublicationsByTopicPipeline` (topic-aware)

- **Vector hit path**: uses `get_similar_publications` to retrieve topic-relevant publications; appends "Focus specifically on the topic" clause; sets strategy to `vector_topic`; includes "match the requested topic" instruction.
- **No vector hits fallback**: falls back to graph-based publications with explicit "INSTRUCTION: No publications matching the topic '…'" notice; sets strategy to `vector_topic_fallback_graph`.

### How it is implemented

- Full pipeline instantiation with three mock dependencies.
- Tests configure `mock_connections.get_person_publications` for chronological data and `mock_ai_service.get_similar_publications` for topic hits.
- `mock_publications_repo.find_abstracts_by_doi` provides abstracts for the graph-fetched publications.
- Asserts on prompt content, `state.debug["retrieval_strategy"]`, and mock call status.

### Value it adds

- **Documents the recent vs recent-by-topic split**: these are separate pipeline classes with different retrieval strategies; tests make the behavioral contract explicit.
- **Protects chronological ordering**: the no-topic variant must not reorder by relevance.
- **Validates deduplication**: version DOIs often produce near-duplicate titles; tests ensure only one copy reaches the LLM.
- **Locks in topic fallback notice**: when no publications match, the LLM must be explicitly told to avoid hallucinating topic relevance.

### Coverage assessment

**Rating: Good — happy paths and key edge cases covered.**

| Variant | Coverage |
|---------|----------|
| RecentPublications (no topic) | Good (ordering, dedup, no-HyDE) |
| RecentByTopic (vector hits) | Good (strategy, clause, instruction) |
| RecentByTopic (no hits fallback) | Good (notice, strategy) |
| Empty topic string | Good (`test_empty_topic_string_behaves_like_no_topic`) |
| Title dedup | Good (`test_dedupes_near_duplicate_titles`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/pipelines/recent.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestRecentPublicationsPipeline` (2): ordering, dedup
- `TestRecentPublicationsPipelineYearFilter` (1): `year_from` / `year_to` on graph fetch
- `TestRecentPublicationsByTopicPipeline` (3): empty topic, vector hits, graph fallback
- Large dedup set: consecutive `Document [N]` numbering after many near-duplicate titles

**Total: 7 tests.**

