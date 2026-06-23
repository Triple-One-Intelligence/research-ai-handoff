## `test_topic_keyword.py`

Source: `api/tests/unit/utils_tests/test_topic_keyword.py`

### What it tests

`preprocess_topic_keyword` in `app.utils.topic_keyword` — normalization before vector queries and prompt generation:

- Whitespace collapse, bullet stripping (`•`)
- Long-input truncation (≤400 chars on word boundary)
- Empty string
- Punctuation-only → fallback token
- Unicode (accented Latin, CJK)
- Exactly 400 characters (no truncation)
- Newlines and tabs collapsed as whitespace

### How it is implemented

- Direct function calls with crafted strings; length and content assertions.

### Value it adds

- **Documents the topic contract** used by pipelines and vector search.
- **Prevents bad inputs** (oversized or punctuation-only strings) from reaching the index.

### Coverage assessment

**Rating: Strong — all documented normalization paths covered.**

| Scenario | Coverage |
|----------|----------|
| Whitespace + bullets | Strong |
| Long-input truncation | Strong |
| Empty / punctuation-only | Strong |
| Unicode / CJK | Strong |
| 400-char boundary | Strong |
| Newlines / tabs | Strong |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/topic_keyword.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 7 module-level tests: collapse/strip, truncation, empty, punctuation fallback, unicode, 400-char boundary, newlines/tabs

**Total: 7 tests.**

