## `test_ai_router.py`

Source: `api/tests/unit/test_ai_router.py`

### What it tests

- **`EntityRef.context_text()`** formatting for `person` and `organization`.
- **`VECTOR_SEARCH_MULTIPLIER`** is an integer constant \(> 1\) used for overfetching vector search candidates.
- **`AIService.get_similar_publications()`** behavior for:
  - **AI service down**: propagation of `AIServiceConnectionError` when embedding fails.
  - **empty result set**: returns an empty list.
  - **person-scoped search**: ensures the publications repository receives the `entity` argument so it can apply scoping rules.

### How it is implemented

- Constructs an `AIService` with `MagicMock()` dependencies (`publications`, `http_client`).
- Uses `AsyncMock` to patch `AIService.embed()`:
  - `side_effect` to simulate AI service outage
  - fixed return value to avoid hitting the real embedding endpoint
- Uses the `MagicMock` `publications.find_similar_by_vector` call args to assert scoping.

### Value it adds

- **Locks in a key retrieval contract**: the similarity search must remain entity-scoped (critical to avoid returning irrelevant publications).
- **Prevents silent behavior changes**: constant type/threshold checks detect accidental refactors that change retrieval volume.
- **Ensures failure modes are explicit**: embedding failures should not be swallowed or converted into misleading empty results.

### Coverage assessment

**Rating: Good for `get_similar_publications` retrieval paths; other `AIService` surfaces live in sibling suites.**

This file covers HyDE-on-retrieval, org scoping, score-threshold audit, `PublicationsError` propagation, and `EntityRef.context_text()`. `embed()`, caches, and streaming are covered in [`test_ai_service.md`](test_ai_service.md), [`test_hyde_and_filters.md`](test_hyde_and_filters.md), and [`test_streaming.md`](test_streaming.md).

| Area | Where tested |
|------|----------------|
| `get_similar_publications` HyDE, org, threshold, errors | This file |
| `embed`, `_post`, caches | `test_ai_service.py`, `test_hyde_and_filters.py` |
| HyDE generation | `test_hyde_and_filters.py` |
| Streaming / SSE | [`test_streaming.md`](test_streaming.md), [`test_ai_service.md`](test_ai_service.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/services/ai.py` | 92.8% |
| `app/schemas/ai.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestEntityRefContextText` (2)
- `TestGetSimilarPublications` (7 async): AI down, empty results, person/org scoping, HyDE generation, threshold audit, `PublicationsError`

**Total: 9 tests** (+ constant check for `VECTOR_SEARCH_MULTIPLIER`).

