## `test_lucene.py`

Source: `api/tests/unit/utils_tests/test_lucene.py`

### What it tests

Lucene query utilities in `app.utils.lucene`:

- **`escape_lucene()`**:
  - escapes Lucene special characters (`+ - & | ! ( ) { } [ ] ^ " ~ * ? : \\ /`)
  - leaves plain text unchanged
  - handles empty strings
- **`build_lucene_query()`**:
  - builds keyword queries with trailing `*` wildcards
  - joins multiple keywords with `AND`
  - ensures escaping is applied where needed (e.g. colon)
- **`normalize_query_for_index()`**:
  - removes punctuation/special chars while keeping alphanumeric, spaces, and underscores
  - returns empty string for empty input

### How it is implemented

- Pure unit tests with direct function calls and expected literal outputs.
- Uses representative special-character strings to validate escaping behavior.

### Value it adds

- **Prevents query injection / syntax breakage**: escaping rules must remain correct to avoid Lucene parser errors.
- **Keeps autocomplete/search stable**: normalization affects indexing and matching behavior; tests reduce regressions from “small” string changes.

### Coverage assessment

**Rating: Strong for pure string utilities — full branch coverage expected.**

All public functions in `app.utils.lucene` are tested. Autocomplete **integration** is in [`test_autocomplete_service.md`](test_autocomplete_service.md).

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/lucene.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestEscapeLucene` (4), `TestBuildLuceneQuery` (3), `TestNormalizeQueryForIndex` (3), `TestBuildLuceneQueryEdgeCases` (3)

**Total: 13 tests.**

