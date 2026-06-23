## `test_d_budget.py`

Source: `api/tests/unit/pipelines/steps/test_d_budget.py`

### What it tests

The D-series steps manage context-window budgeting — computing token limits, fitting publications and ranked lists to those limits, and formatting ranked sections:

1. **D1 `ComputeDataBudget`** — Delegates to the shared `data_budget()` utility and asserts parity.
2. **D2 `ReserveBudgetForGraphSections`** — Subtracts graph-section tokens from total budget; clips to zero when graph text exceeds budget.
3. **D3 `FitPublicationsToBudget`** — Joins `core_text` + `abstract_text` into fitted strings; zero budget returns empty.
4. **D4 `BuildNumberedDocumentBlocks`** — Formats a list of strings as "Document [N]\n..." blocks; handles empty input.
5. **D5–D8 `FetchRanked*` steps** — Four ranked-data fetch steps (collaborating orgs for person, related orgs for org, coauthors for person, external collaborators for org) delegating to connections repository.
6. **D9 `FitRankedLinesToBudget`** — Token-budget trimming for ranked lines.
7. **D10 `WrapRankedSectionWithHeader`** — Adds a header with entry count (singular/plural/zero).
8. **Ranked line formatters** (`format_ranked_org_lines`, `format_ranked_person_lines`) — Numbered list formatting with metric suffix and UUID-suffix cleaning.
9. **`trim_ranked_rows_for_llm_context`** — Semantic prefix trimming that keeps plateau ties, respects `max_rows`, and handles small inputs.

### How it is implemented

- D1 calls the step and compares against the shared `data_budget()` and `tokens()` utilities directly.
- D2 uses known-length strings (char count ÷ 4 ≈ tokens) for deterministic assertions.
- D3/D4 use small evidence tuples and string lists.
- D5–D8 use the `mock_connections` fixture and assert returned data.
- D9 uses short token-sized lines.
- D10 asserts on header text patterns (singular/plural/empty).
- `trim_ranked_rows_for_llm_context` tests use realistic plateau + tail distributions.

### Value it adds

- **Prevents context overflow**: budget computation is the last guard before the LLM; errors here cause truncation or API failures.
- **Documents the numbered-block format**: downstream citation logic depends on "Document [N]" markers.
- **Validates ranked-list intelligence**: the semantic prefix trimmer avoids presenting a misleadingly complete picture to the LLM by cutting at meaningful score plateaus.
- **Guards formatting contracts**: person name UUID stripping and metric-suffix wording flow into visible output.

### Coverage assessment

**Rating: Strong — all substeps exercised with boundary conditions.**

| Step | Coverage |
|------|----------|
| D1 (compute budget) | Minimal (parity check) |
| D2 (reserve for graph) | Good (normal + overflow) |
| D3 (fit pubs) | Good (normal + zero budget) |
| D4 (numbered blocks) | Good (multi + empty) |
| D5–D8 (fetch ranked) | Smoke (passthrough) |
| D9 (fit lines) | Good (budget trim) |
| D10 (header) | Good (singular/plural/empty) |
| Formatters | Good (org + person with UUID) |
| `trim_ranked_rows_for_llm_context` | Strong (plateau, ties, max_rows, small input) |
| D3 large list truncation | Good (`test_large_list_preserves_order_and_truncates_cleanly`) |
| D9 all lines over budget | Good (`test_all_lines_exceed_budget_returns_empty`) |
| Person lines without `#` | Good (`test_person_lines_no_hash_in_name`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/d_budget.py` | 98.2% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestD1ComputeDataBudget` (2): legacy parity + very long instruction, `TestD2ReserveBudgetForGraphSections` (2), `TestD3FitPublicationsToBudget` (3)
- `TestD4BuildNumberedDocumentBlocks` (2), `TestD5D6D7D8FetchRanked` (4)
- `TestD9FitRankedLinesToBudget` (2), `TestD10WrapRankedSectionWithHeader` (3)
- `TestRankedLineFormatters` (3), `TestTrimRankedRowsForLlmContext` (4)

**Total: 25 tests.**

