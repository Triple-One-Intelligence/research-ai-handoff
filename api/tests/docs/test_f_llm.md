## `test_f_llm.py`

Source: `api/tests/unit/pipelines/steps/test_f_llm.py`

### What it tests

The F-series steps handle LLM interaction — system prompt selection, sampling option resolution, and two-phase streaming:

1. **F1 `SelectSystemPromptForPipelineKind`** — Maps pipeline kind to the correct system prompt constant:
   - `synthesis` → `SYSTEM_PROMPT` (full narrative prompt)
   - `ranked_list` → `SYSTEM_PROMPT_RANKED` (lean list prompt)
   - unknown kind → `ValueError`
2. **F2 `SelectLlmSamplingOptions`** — Retrieves per-pipeline LLM options from `PIPELINE_LLM_OPTS`:
   - returns the correct preset for a known `PipelineName`
   - returned dict is a defensive copy (mutation does not contaminate the shared constant)
3. **F3 `StreamTwoPhaseLlmResponse`** — Orchestrates the two-phase SSE stream:
   - phase 1 streams main response tokens; phase 2 streams a condensed summary
   - phase change marker is emitted between phases
   - phase 2 uses `SUMMARY_SYSTEM_PROMPT_DEFAULT` and `SUMMARY_MAX_TOKENS`
   - custom summary system prompt can override the default
   - error frame in phase 1 short-circuits (no phase 2 call)
   - `include_summary=False` skips phase 2 entirely (no phase_change marker, single AI call)
   - `include_summary=True` is the default

### How it is implemented

- F1/F2 import and compare against the prompt/options constants directly.
- F3 uses `mock_ai_service` with `side_effect` lists to simulate two sequential streaming calls.
- `collect_stream_text` from conftest drains the `StreamingResponse` body for assertion.
- Asserts on call counts (`streaming_chat.call_count`) and call argument payloads to verify the correct messages and options reach the AI service.

### Value it adds

- **Locks in the two-phase streaming contract**: the frontend depends on `phase_change` markers and `[DONE]` sentinels; any change breaks the SSE protocol.
- **Prevents prompt contamination**: the defensive copy test ensures per-pipeline options cannot be accidentally mutated at runtime.
- **Documents error recovery**: the short-circuit test ensures a broken phase 1 does not trigger an unnecessary (and potentially confusing) summary call.
- **Protects opt-out path**: pipelines that disable the summary phase (e.g., ranked lists) must not emit phase_change or call the AI twice.

### Coverage assessment

**Rating: Strong — all F-series steps well-exercised including edge paths.**

| Step | Coverage |
|------|----------|
| F1 (system prompt) | Complete (synthesis, ranked, error) |
| F2 (sampling options) | Good (lookup + copy safety) |
| F3 (two-phase stream) | Strong (happy path, custom prompt, error short-circuit, opt-out, default) |

Low-level SSE parsing: [`test_streaming.md`](test_streaming.md). Router smoke: [`test_pipelines.md`](test_pipelines.md).

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/f_llm.py` | 91.9% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestF1SelectSystemPromptForPipelineKind` (3)
- `TestF2SelectLlmSamplingOptions` (5): mapping per enum member, unknown name, copy safety
- `TestF3StreamTwoPhaseLlmResponse` (7): tokens+summary, condensed prompt, custom system prompt, error frame, `sources_event` forwarding, `include_summary` false/true default

**Total: 15 tests.**

