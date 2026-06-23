## `test_e_prompt.py`

Source: `api/tests/unit/pipelines/steps/test_e_prompt.py`

### What it tests

The E-series steps handle final prompt assembly — building the user prompt, appending topic clauses, and annotating list pipelines:

1. **E1 `BuildPipelineUserPrompt`** — Assembles the full user prompt from entity context, pipeline instruction, language directive, and optional content sections:
   - includes entity's `context_text()` and the pipeline instruction
   - defaults to English language section
   - supports Dutch ("nl") language
   - filters out empty/None sections from the prompt body
2. **E2 `AppendTopicClauseToInstruction`** — Conditionally appends topic-focus instructions to the base pipeline instruction:
   - `query` mode: appends "Focus specifically on the topic…"
   - `hint` mode: appends "If there is no clear connection…" (honest-assessment clause)
   - empty/whitespace topic is a no-op
   - unknown mode raises `ValueError`
3. **E3 `AnnotateListPipelineInstructions`** — Emits contextual annotations for list-type pipelines:
   - document count metadata ("Publications available in context: N")
   - zero documents → no annotation
   - "no publications matching" instruction only when a topic is present and vector is empty

### How it is implemented

- Direct instantiation of step classes (no external dependencies needed — pure logic).
- Asserts on string containment and absence for prompt fragments.
- E2 uses parametric calls with different modes and edge inputs.
- E3 checks the returned list structure for specific instruction fragments.

### Value it adds

- **Protects the prompt contract**: the LLM receives exactly what these steps produce; regressions in wording, ordering, or missing sections directly affect output quality.
- **Documents the topic clause logic**: the difference between "query" (assertive filter) and "hint" (honest assessment) modes is subtle and must be preserved.
- **Prevents silent section loss**: empty-section filtering ensures no orphaned whitespace in the prompt, while genuine sections are never dropped.

### Coverage assessment

**Rating: Good — all modes exercised; boundary inputs tested.**

| Step | Coverage |
|------|----------|
| E1 (build prompt) | Good (entity, language, sections filtering) |
| E2 (topic clause) | Complete (query, hint, empty, error) |
| E3 (list annotations) | Good (count, zero, topic+empty vector, no-match only when topic set) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/e_prompt.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestE1BuildPipelineUserPrompt` (5): entity, languages, filter empty sections, **section order**
- `TestE2AppendTopicClauseToInstruction` (4): query, hint, empty, unknown mode
- `TestE3AnnotateListPipelineInstructions` (4): count, zero docs, topic+vector hits, no-match instruction

**Total: 13 tests.**

