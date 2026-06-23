## `test_autocomplete_service.py`

Source: `api/tests/unit/utils_tests/test_autocomplete_service.py`

### What it tests

The autocomplete business logic in `app.services.autocomplete.AutocompleteService`:

- **Input validation**:
  - rejects short/empty/whitespace/`None` queries with `InvalidQueryError`
- **Happy paths**:
  - maps repository rows to `Suggestions` / `AutocompleteSuggestion`
  - supports mixed result types and preserves repository ordering
  - empty repository result returns an empty suggestions list
- **Parameter construction**:
  - tokenization/normalization of query into `keywords`, `first_keyword`, `clean_query`
  - lucene query generation included in repository call params
  - passes API `limit` and fulltext prefetch `fulltext_candidate_limit`
  - forwards ranking weights from settings into `ranking_weights`
- **Error handling and edge cases**:
  - propagates Neo4j `ServiceUnavailable` and `RuntimeError`
  - propagates domain `AutocompleteError`
  - skips unknown suggestion types rather than crashing
  - query that normalizes to no tokens returns empty results

### How it is implemented

- Creates the service with a mocked repository (`repo.search`) to return rows or raise exceptions.
- Patches `app.services.autocomplete.settings` to assert the full ranking-weight mapping is passed to the repository.
- Uses direct assertions against the `repo.search.call_args.kwargs` contract.

### Value it adds

- **Stabilizes user-facing search behavior**: autocomplete is a top UX entrypoint; these tests keep ranking and shaping stable.
- **Prevents silent relevance regressions**: ranking weights and query-normalization are easy to break during tuning.
- **Ensures predictable failures**: distinguishes invalid input (400) from upstream/service errors (503/500), via exception propagation.

### Coverage assessment

**Rating: Strong for service logic — router HTTP mapping tested in `test_api_endpoints.py`.**

| Area | Coverage |
|------|----------|
| Query validation | Strong |
| Row → `Suggestions` mapping | Good |
| Ranking weight forwarding | Strong |
| Unknown type skipping | Good |
| Lucene query generation (indirect) | Good (`lucene_query` in kwargs) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/services/autocomplete.py` | 95.5% |
| `app/repositories/autocomplete.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestValidation` (3), `TestHappyPath` (4), `TestParameters` (4)
- `TestErrorHandling` (3), `TestLimitBoundary` (2), `TestEdgeCases` (4): duplicate display names preserve order

**Total: 20 tests.**

