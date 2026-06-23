## `test_prompts.py`

Source: `api/tests/unit/test_prompts.py`

### What it tests

This module tests the **central prompts registry** in `app.prompts`, including:

- `PipelineName` enum:
  - contains exactly the expected set of pipeline names (11 members including topic/alias pipelines)
  - enum values follow the lowercase naming convention
- `PIPELINE_PROMPTS` and `PIPELINE_LLM_OPTS`:
  - completeness: every pipeline has a prompt and LLM options
  - no extra keys: registry keys match `PipelineName` exactly
  - basic sanity: prompts are non-trivial strings; LLM opts include `temperature`
- `PIPELINE_INCLUDE_SUMMARY`:
  - completeness: every pipeline has a boolean summary flag
  - no extra keys: keys match `PipelineName`
  - `pipeline_includes_summary()` helper reads from the map and defaults unknown names to `True`
- `LANGUAGE_ADJECTIVES`:
  - expected languages exist (`en`, `nl`)
  - adjectives are simple lowercase alpha strings
- `LABELS` (`PipelineLabels` dataclass instance):
  - all fields are present and non-empty strings
- Prompt templates:
  - HyDE and language templates contain required placeholders and format cleanly
  - system prompt variants have expected relative sizes and content cues
  - CV prompt enforces single combined collaborations list
  - `SUMMARY_SYSTEM_PROMPT_DEFAULT` mentions bullet points
  - `SUMMARY_SYSTEM_PROMPT_NARRATIVE` preserves named-researcher framing and same-language rule
  - `SUMMARY_SYSTEM_PROMPT_NARRATIVE_ORGANIZATION` targets research organisations
  - `LAYMAN_ORGANIZATION_NARRATIVE_SUFFIX` targets portfolio narrative (no single-publication focus)
  - `summary_system_prompt_for()` returns narrative variants for layman/CV pipelines and default for others; layman + organization entity → org-specific narrative prompt

### How it is implemented

- Pure unit tests with direct imports from `app.prompts` and basic assertions.
- Uses string containment checks for required placeholders and basic formatting smoke tests.
- Uses enum iteration to verify registry completeness and prevent drift.

### Value it adds

- **Prevents prompt registry drift**: adding/removing a pipeline must update prompts/options, or tests fail immediately.
- **Catches breaking template edits**: placeholder removal/rename or invalid formatting becomes a fast failure.
- **Keeps UI/UX strings stable**: labels and language adjectives feed user-visible copy; tests enforce non-empty, consistent structures.

### Coverage assessment

**Rating: Strong for registry completeness — appropriate scope for a static prompts module.**

This file fully covers what it sets out to test: enum completeness, prompt/LLM-opt/summary-flag parity, template placeholders, and basic formatting. It does **not** attempt to validate prompt *quality* or LLM behavior (correct for unit tests).

| Area | Coverage |
|------|----------|
| `PipelineName` / `PIPELINE_PROMPTS` / `PIPELINE_LLM_OPTS` sync | Complete |
| `PIPELINE_INCLUDE_SUMMARY` sync + helper | Complete |
| Template placeholder sanity | Good |
| Summary prompt selection (`summary_system_prompt_for`) | Good (narrative, org-narrative, default) |
| Runtime prompt selection in routers | [`test_pipelines.md`](test_pipelines.md) |
| `SYSTEM_PROMPT` shorter than ranked variant | Good (`test_system_prompt_ranked_is_shorter_than_full`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/prompts.py` | 96.7% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestPipelineName` (4), `TestPipelinePromptsCompleteness` (5), `TestLanguageAdjectives` (2)
- `TestLabels` (2), `TestPromptTemplates` (7+): incl. ranked vs synthesis prompt rules

**Total: ~20 tests.**

