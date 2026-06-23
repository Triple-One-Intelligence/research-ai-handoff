## `test_pagination.py`

Source: `api/tests/unit/utils_tests/test_pagination.py`

### What it tests

Cursor and pagination utilities in `app.utils.pagination`:

- **Cursor encoding/decoding**:
  - `encode_cursor()` + `decode_cursor()` roundtrip for valid payloads
  - invalid cursor strings and invalid payload shapes raise `InvalidCursorError`
  - `decode_cursor(None, ...)` returns `{}` to simplify optional cursor handling
- **Pair decoding helpers**:
  - `decode_cursor_pair()` returns `(None, None)` when cursor absent
  - returns correct values for a valid cursor
  - rejects invalid cursors
- **Cursor extraction from result lists**:
  - `extract_people_cursor()`:
    - returns `None` when no “extra item” exists, when limit is 0, or when required fields are blank
    - falls back to `.name` when `.sort_name` is absent
  - `extract_organization_cursor()` lowercases names and requires non-blank name/id
  - `extract_publication_cursor()`:
    - enforces required row keys (`sort_key`, `year_group`, and `year` depending on mode)
    - uses the row-provided `sort_key` rather than reconstructing from title
    - supports “title sort” vs “year sort” cursor payload shapes
    - uses year fallback when `parse_year()` can’t parse
- **Publication cursor decoding**:
  - `decode_publication_cursor()` enforces cursor shape consistent with selected sort mode
- **Page trimming**:
  - `trim_page()` slices results to the requested limit with sane behavior for non-positive limits

### How it is implemented

- Uses small Pydantic objects (`Person`, `Organization`) and minimal dict rows for publications.
- Uses `pytest.mark.parametrize` to cover multiple invalid payload shapes and sort modes.
- Patches `parse_year()` to force fallback branches deterministically.

### Value it adds

- **Locks down pagination stability**: cursor formats must remain stable across backend/frontend releases.
- **Prevents subtle data bugs**: publication cursor shape differs by sort mode; tests catch mismatches early.
- **Keeps error handling predictable**: invalid cursor handling is a security and UX requirement (clear 400s instead of 500s).

### Coverage assessment

**Rating: Strong — comprehensive for cursor encode/decode/extract.**

This is one of the most thorough utility test modules. It aligns well with `app.repositories.queries` keyset logic tested in `test_queries.py`.

| Area | Coverage |
|------|----------|
| `encode_cursor` / `decode_cursor` | Strong |
| Publication cursor year vs title modes | Strong |
| People/org cursor extraction | Strong |
| `trim_page` | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/pagination.py` | 97.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 25 module-level tests: cursor roundtrip/validation, people/org/publication extract & decode, `trim_page`, title-mode cursor requires `sort_has_year`

**Total: 25 tests.**

