## `test_topic_wide_pool_filter.py`

Source: `api/tests/unit/pipelines/test_topic_wide_pool_filter.py`

### What it tests

The `load_wide_pool_and_filter_by_subject` orchestration helper that fetches a large publication pool and runs G1 topic filtering on it:

1. **`g1_top_k` forwarding** — The `top_k` parameter passed to the filter step matches the configured `g1_top_k` value. Validates parameter threading through the helper.
2. **Fallback prefix when G1 empty** — When G1 returns no publications (`filtered_publications=[]`), the helper falls back to the head of the wide pool, limited by `empty_evidence_fallback_head`.
3. **No fallback when disabled** — When `empty_evidence_fallback_head=None` and G1 returns empty, the outcome contains an empty evidence list (no fallback).

### How it is implemented

- Uses `monkeypatch` to replace `fetch_publications_year_desc_for_request` with a coroutine returning a fixed publication list.
- Injects a `MagicMock` filter step with `AsyncMock(return_value=G1Result(...))` to control filtering output.
- Uses a `pipeline_request` fixture providing a minimal mock request object.
- Asserts on `outcome.evidence_publications` and `filter_step.run.await_args.kwargs["top_k"]`.

### Value it adds

- **Documents the fallback contract**: when topic filtering yields nothing, the system must decide between showing unrelated head-of-pool publications or showing nothing — this test codifies both behaviors.
- **Validates parameter threading**: `g1_top_k` is a tuning knob that controls how many publications the vector index returns; incorrect forwarding silently degrades filtering quality.
- **Protects against silent empty results**: without the fallback, a typo in a topic could produce a blank response; the test makes the fallback mechanism explicit.

### Coverage assessment

**Rating: Good — key paths and parameter contracts covered.**

| Scenario | Coverage |
|----------|----------|
| Parameter forwarding (top_k) | Tested |
| G1 returns results (passthrough) | Tested |
| G1 empty + fallback configured | Tested |
| G1 empty + no fallback | Tested |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/topic_wide_pool_filter.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `test_forwards_g1_top_k`
- `test_fallback_prefix_when_g1_empty`
- `test_empty_evidence_when_no_fallback`
- `test_fetch_receives_pool_limit_and_year_filters`
- `test_g1_strict_subset_of_pool`

**Total: 5 tests.**

