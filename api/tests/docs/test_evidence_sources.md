## `test_evidence_sources.py`

Source: `api/tests/unit/pipelines/test_evidence_sources.py`

### What it tests

`source_dict_rows_from_vector_hits` — maps `SimilarPublication` instances to flat dicts for the SSE `sources` frame:

- Field mapping (`doi`, `title`, `year`, `category`, `score`)
- `abstract_present` boolean (not full abstract text)
- No abstract → `abstract_present` false
- Multiple hits: length and order preserved

### How it is implemented

- Builds `SimilarPublication` fixtures; asserts dict rows.

### Value it adds

- **Stable frontend citation schema** — field names and types must not drift.
- **Documents abstract presence flag** — UI uses boolean, not full text in sources frame.

### Coverage assessment

**Rating: Good — happy path, no-abstract, and multi-hit cases.**

| Scenario | Coverage |
|----------|----------|
| Full fields | Strong |
| Missing/None abstract | Strong |
| Multiple hits order/length | Strong |
| Missing title or year only | Partial (via full-field test) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/evidence_sources.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `test_source_dict_rows_from_vector_hits_maps_fields`
- `test_publication_with_no_abstract_marks_abstract_present_false`
- `test_multiple_hits_preserves_length_and_order`

**Total: 3 tests.**

