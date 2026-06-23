## `test_pipelines.py`

Source: `api/tests/unit/test_pipelines.py`

**Scope note:** Step-level pipeline tests (A–G) live under [`api/tests/unit/pipelines/steps/`](../../unit/pipelines/steps/) with docs [`test_a_publications.md`](test_a_publications.md) through [`test_g_topic.md`](test_g_topic.md). End-to-end pipeline `build_user_prompt` / `run` tests live under [`api/tests/unit/pipelines/pipelines/`](../../unit/pipelines/pipelines/) (e.g. [`test_ranked_pipelines.md`](test_ranked_pipelines.md), [`test_recent_pipelines.md`](test_recent_pipelines.md)). This file focuses on **shared utilities**, **prompt formatting**, **lightweight pipeline prompt smoke**, **HTTP `/pipeline/{type}`**, and **two-phase streaming** on `StreamTwoPhaseLlmResponse`.

### What it tests

1. **Budget utilities** (`app.utils.budget`): `tokens`, `fit_ranked_lines`, `fit_publications` (stage-1 abstract strip, stage-2 drop, negative budget), `data_budget`.
2. **Prompt formatting** (`app.utils.pipeline_prompt_formatting`): document blocks, publication entries, ranked headers, abstract resolution, `build_pipeline_user_message` (incl. filtering empty/None sections).
3. **Pipeline prompt smoke** (direct class tests): `TopOrganizationsPipeline`, `TopCollaboratorsPipeline`, `RecentPublicationsPipeline` — person/org/empty and topic vector/fallback paths. Deeper ranked/recent coverage: dedicated pipeline test modules.
4. **`build_llm_payload`**: structure, streaming flag, model, `num_ctx`, `num_predict`.
5. **FastAPI `/pipeline/{type}`**: validation matrix, parametric dispatch, context failure, Ollama error sanitization, streaming smoke, topic max length.
6. **`StreamTwoPhaseLlmResponse`**: malformed SSE skipped, summary phase prompt, `include_summary=False`.

### How it is implemented

- Pure function tests for budget/formatting; `MagicMock` repos for pipeline classes.
- Router: `build_registry` stub, `_override_pipeline_dependencies`, `TestClient`.
- Streaming: mock `ai.streaming_chat` side effects; helpers mirror [`api/tests/unit/pipelines/conftest.py`](../../unit/pipelines/conftest.py).

### Value it adds

- **Single place for budget + formatting contracts** consumed by all pipelines.
- **Router validation layer** before pipeline code runs.
- **Two-phase SSE contract** alongside [`test_streaming.md`](test_streaming.md) (low-level) and [`test_f_llm.md`](test_f_llm.md) (step F3).

### Coverage assessment

**Rating: Strong for utilities and router; pipeline E2E detail is in `unit/pipelines/`.**

| Area | Coverage |
|------|----------|
| Budget utilities | Strong |
| Prompt formatting / `build_pipeline_user_message` | Strong |
| Top orgs / collaborators / recent (smoke) | Good — see also ranked/recent docs |
| `/pipeline/{type}` routing + validation | Strong |
| Two-phase streaming (step class) | Good |
| `build_llm_payload` | Good |
| OOP step sequences A–G | [`test_*` step docs](test_a_publications.md) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/utils/budget.py` | 100.0% |
| `app/utils/pipeline_prompt_formatting.py` | 100.0% |
| `app/routers/pipeline.py` | 89.1% |
| `app/pipelines/steps/f_llm.py` | 91.9% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestTokens` (4), `TestFitRankedLines` (6), `TestFitPublications` (9), `TestDataBudget` (3)
- `TestPubBlocks` (4)
- `TestTopOrganizationsContext` (3 async), `TestTopCollaboratorsContext` (4 async), `TestRecentPublicationsContext` (4 async)
- `TestLlmPayload` (5), `TestPipelineEndpointValidation` (14+ parametrized), `TestTwoPhaseStreaming` (3 async)
- `TestBuild` (6), `TestRankedHeader` (3), `TestPubEntry` (6), `TestFindAbstract` (5), `TestPipelineRequestTopicValidation` (1)

**Total: 89 tests** (including parametrized pipeline type and entity-restriction cases).

