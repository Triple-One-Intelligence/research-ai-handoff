## `test_formatters.py`

Source: `api/tests/unit/utils_tests/test_formatters.py`

### What it tests

Formatting helpers in `app.utils.formatters` and one shared parsing helper:

- **`clean_name()`**:
  - strips UUID/hash suffixes (e.g. `#uuid`)
  - normalizes leading comma artifacts
  - treats whitespace/`None` as empty
- **`clean_title()`**:
  - accepts string or list-of-strings inputs (picks the first usable)
  - treats whitespace-only, empty lists, and non-strings as `None`
- **`parse_year()`** (`app.utils.pagination`):
  - parses ints and numeric strings
  - rejects invalid strings and boolean values
- **`_normalize_versions()`**:
  - returns `None` when versions isn’t a list
  - filters invalid entries and normalizes year to int-or-None
  - drops entries missing DOI or with blank DOI
- **Entity list formatting**:
  - `format_people()` preserves `sort_name` only if it is a string
  - missing required keys raise `KeyError` (fast-fail on unexpected row shapes)
  - `format_organizations()` and `format_publications()` enforce required keys and normalize fields

### How it is implemented

- Uses minimal row dicts shaped like repository outputs.
- Uses `pytest.raises` to assert “hard failures” for missing required keys.
- Verifies normalization behavior on messy mixed-type inputs (common with heterogeneous graph properties).

### Value it adds

- **Keeps API output stable**: these formatters are used to shape raw Neo4j rows into schema objects.
- **Hardens against dirty graph data**: normalization prevents crashes and keeps pagination/cursors consistent.
- **Catches contract breaks early**: required-key `KeyError` assertions make it obvious when Cypher query outputs drift.

### Coverage assessment

**Rating: Good for happy paths and key failure modes.**

| Function | Coverage |
|----------|----------|
| `clean_name`, `clean_title`, `parse_year` | Good |
| `_normalize_versions` | Good |
| `format_people`, `format_organizations`, `format_publications` | Good |
| `clean_name` multiple `#` segments | Good |
| `format_organizations` happy path | Good |
| `format_publications` empty vs null versions | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/formatters.py` | 100.0% |
| `app/utils/pagination.py` | 96.8% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 14 module-level tests across `clean_name`, `clean_title`, `parse_year`, `_normalize_versions`, `format_*`, missing-key errors

**Total: 14 tests.**

