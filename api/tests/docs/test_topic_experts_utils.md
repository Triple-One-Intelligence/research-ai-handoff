## `test_topic_experts_utils.py`

Source: `api/tests/unit/utils_tests/test_topic_experts_utils.py`

### What it tests

Utility functions from `app.utils.topic_experts` that support the topic-experts pipeline:

1. **`prioritize_context_org_affiliations`** — Reorders an affiliation list so the context organization (the one the user is exploring from) appears first.
2. **`aggregate_topic_experts_for_payload`** — Aggregates raw edge data (author→DOI with scores) into a ranked expert list:
   - ranks by highest individual score across publications
   - respects `max_experts` cap
   - limits evidence DOIs per expert to `max_evidence`
   - prioritizes context organization in affiliation ordering
3. **`escape_markdown_inline`** — Escapes markdown special characters (`[`, `]`, `*`) in inline text.
4. **`build_topic_experts_prose_stream`** — Builds the complete SSE payload (sources, entity mentions, prose body) from an expert list:
   - deduplicates DOIs across experts (assigns unique citation numbers)
   - citation markers (`[N]`) appear correctly in the prose body
   - entity mentions contain all experts with correct IDs

### How it is implemented

- Direct function calls with constructed input data (affiliation dicts, edge lists, expert payload dicts).
- Asserts on ordering, counts, set operations, and string patterns.
- No mocks needed — all functions are pure.

### Value it adds

- **Protects the citation deduplication logic**: shared DOIs across experts must receive a single citation number; duplicates would confuse the frontend.
- **Documents ranking semantics**: experts are ranked by their best individual publication score, not aggregate score — the test makes this explicit.
- **Validates markdown safety**: unescaped `[` or `*` in author names would break markdown rendering in the frontend.
- **Ensures affiliation prioritization**: the context org appearing first improves LLM output relevance.

### Coverage assessment

**Rating: Good — core aggregation and formatting logic covered.**

| Function | Coverage |
|----------|----------|
| `prioritize_context_org_affiliations` | Minimal (single reorder) |
| `aggregate_topic_experts_for_payload` | Good (ranking, caps, evidence limit) |
| `escape_markdown_inline` | Minimal (single pattern) |
| `build_topic_experts_prose_stream` | Strong (dedup, EN/NL empty, skip no-DOI, skip no valid evidence, markdown escape) |
| `affiliations_by_author_rows` | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/topic_experts.py` | 99.1% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 11 module-level tests: prioritize affiliations, aggregate ranking/caps, markdown escape, prose stream (dedup, empty EN/NL, skip evidence/expert, title escape), affiliations grouping

**Total: 11 tests.**

