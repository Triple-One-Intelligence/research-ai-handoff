## `test_c_retrieval.py`

Source: `api/tests/unit/pipelines/steps/test_c_retrieval.py`

### What it tests

The C-series steps implement the RAG retrieval layer — strategy selection, HyDE generation, vector retrieval, and evidence formatting:

1. **C1 `DecideRetrievalStrategy`** — The branching oracle that picks one of several strategies based on pipeline mode, publication count, topic, and vector hit status:
   - `summary` + small set → `graph_first`
   - `summary` + large set + topic → `vector_hyde_topic`
   - `summary` + large set + no topic → `vector_hyde`
   - `recent` + no topic → `graph_recent`
   - `recent` + topic with hits → `vector_topic`
   - `recent` + topic no hits → `vector_topic_fallback_graph`
   - unknown mode → `ValueError`
2. **C2 `GenerateHydeHypotheticalAbstract`** — Delegates to `AIService.generate_hypothetical_document`.
3. **C3 `VectorRetrievePublications`** — Calls `get_similar_publications` and wraps results as `SimilarPublication` models.
4. **C4 `PublicationsToEvidenceBlocks`** — Converts publication objects (multiple shapes) into `EvidenceTuple` blocks:
   - handles `PublicationWithAbstract`, `SimilarPublication`, and legacy dicts
   - filters title-as-abstract duplicates (same legacy-data guard as A5)
   - truncates long abstracts with ellipsis (~800 chars)
   - omits empty/None abstract lines

### How it is implemented

- C1 uses direct instantiation with varied parameter combinations to exercise all branches; no mocks needed.
- C2/C3 use the shared `mock_ai_service` fixture from `conftest.py`.
- C4 tests construct publication models directly and assert on string contents of `core_text` and `abstract_text`.
- Edge cases tested: missing fields produce minimal core text; long abstracts are truncated; title duplication is caught.

### Value it adds

- **Documents the retrieval strategy decision tree**: this is the most complex branching in the pipeline; tests serve as an executable specification.
- **Ensures HyDE and vector paths are wired correctly**: a broken delegation would silently produce empty or wrong context.
- **Locks in evidence formatting**: the `EvidenceTuple` format directly feeds the LLM; unexpected field ordering or missing lines degrade output.
- **Guards abstract quality filters**: the title-as-abstract filter at C4 level catches duplicates that slip through from vector retrieval (as opposed to A5 which handles entity-scoped pubs).

### Coverage assessment

**Rating: Strong — all branches and models exercised.**

| Step | Coverage |
|------|----------|
| C1 (strategy decisions) | Complete (all enum variants + error) |
| C2 (HyDE) | Minimal (delegation smoke) |
| C3 (vector retrieve) | Good (model wrapping) |
| C4 (evidence blocks) | Strong (3 shapes, truncation, title-filter, empty) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/c_retrieval.py` | 98.8% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestC1DecideRetrievalStrategy` (8): all modes, fallback, exact threshold, unknown mode
- `TestC2GenerateHyDE` (2): delegation, language forwarded
- `TestC3VectorRetrievePublications` (2): model wrap, empty vector
- `TestC4PublicationsToEvidenceBlocks` (9): shapes, truncation, title-as-abstract filter

**Total: 21 tests.**

