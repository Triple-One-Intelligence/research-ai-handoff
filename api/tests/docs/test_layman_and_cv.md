## `test_layman_and_cv.py`

Source: `api/tests/unit/pipelines/pipelines/test_layman_and_cv.py`

### What it tests

End-to-end `build_user_prompt` integration tests for the two synthesis pipelines — `LaymanSummaryPipeline` and `NwoCvPipeline`:

#### `LaymanSummaryPipeline`

- **Graph-first path** (small pub set, no topic): all publications and graph context (affiliations + collaborators) reach the prompt; HyDE/vector retrieval never fires.
- **Organisation narrative**: org entities get the `ORGANISATION NARRATIVE` suffix in the instruction so the LLM synthesises portfolio-wide themes.
- **Vector/HyDE path** (large pub set, no topic): HyDE is seeded, vector retrieval returns top-K similar publications, no topic clause is appended.
- **Topic with G1 filter** (small set + topic): G1 vector filter runs, only on-topic publications reach the prompt, HyDE is never used, "honest assessment" hint clause is present.
- **Topic with zero hits** (fallback): G1 returns nothing → head of wide pool is used with explicit "No publications matching" notice.

#### `NwoCvPipeline`

- **No-topic default**: graph-first strategy, no topic clause, no vector calls.
- **Organisation CV**: no layman-specific org suffix (`ORGANISATION NARRATIVE` absent); uses CV-specific instruction text.
- **Topic filter**: same G1 behavior as layman — on-topic only, hint clause present.
- **Topic zero-hits fallback**: same notice as layman pipeline.

### How it is implemented

- Instantiates the full pipeline class with `mock_connections`, `mock_publications_repo`, and `mock_ai_service`.
- Calls `pipeline.build_user_prompt(PipelineRequest(...), state)` and asserts on the returned prompt string.
- Verifies `state.debug` contains expected metadata (strategy, filtered_count, topic).
- Uses `assert_not_called()` / `assert_awaited_once()` on mocks to confirm correct path execution.

### Value it adds

- **Integration coverage**: exercises the full step-chain composition (A→B→C→D→E→G) as wired in each pipeline class.
- **Locks in retrieval strategy selection**: strategy metadata in `state.debug` is a hard contract with the frontend debug panel.
- **Protects topic-aware behavior**: the topic filtering path is the primary user-facing differentiator; regressions break relevance.
- **Documents org vs person divergence**: ensures person and org entities follow the correct branches without cross-contamination.

### Coverage assessment

**Rating: Strong — covers all major branching paths for both pipelines.**

| Path | LaymanSummary | NwoCv |
|------|:---:|:---:|
| Graph-first (no topic, small set) | Tested | Tested |
| Vector/HyDE (large set, no topic) | Tested | — |
| Topic + G1 hits | Tested | Tested |
| Topic + G1 zero hits (fallback) | Tested | Tested |
| Organisation entity | Tested | Tested |
| Org layman portfolio rules | Good |
| `state.sources` vs Document block count | Good |
| CV topic vector + fallback | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/pipelines/layman.py` | 100.0% |
| `app/pipelines/pipelines/cv.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestLaymanSummaryPipeline` (7 async): graph-first, sources alignment, Dutch language clause, org rules, HyDE large set, topic+G1, topic fallback
- `TestNwoCvPipeline` (4 async): no topic graph-first, org without layman suffix, topic vector, topic fallback

**Total: 11 tests.**

