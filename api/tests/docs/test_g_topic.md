## `test_g_topic.py`

Source: `api/tests/unit/pipelines/steps/test_g_topic.py`

### What it tests

The G-series steps implement topic-aware filtering and analysis — subject-based publication filtering, collaboration scoping, partner aggregation, evidence selection, and theme classification:

1. **G1 `FilterPublicationsBySubject`** — Filters publications by semantic relevance to a topic:
   - `vector` mode (default): intersects vector-retrieved DOIs with the entity's publication set and attaches scores
   - `rules` mode: case-insensitive title substring matching
   - empty subject returns empty result
   - `llm_batch` mode raises `NotImplementedError` (reserved for future use)
2. **G2 `FilterToExternalCollaborationScope`** — Drops items belonging to the anchor entity's own organization:
   - filters by `organization_id` match against `own_org_id`
   - missing `own_org_id` returns items unchanged
   - unknown scope raises `ValueError`
3. **G3 `AggregatePartnersFromPublications`** — Counts person/organization occurrences across publications and produces sorted ranked lines:
   - person dimension counts from `authors` arrays
   - organization dimension counts from `organizations` arrays
   - results sorted by descending count
4. **G4 `SelectEvidencePackForSubjectMining`** — Chooses between titles-only and titles-with-abstracts mode based on a publication count threshold:
   - above threshold: emits title bullet lines only (`EvidencePack.mode == "titles_only"`)
   - below threshold: includes indented abstracts
5. **G6 `ClassifyPublicationsIntoStrategicThemes`** — Stub implementation that reports everything as unclassified (placeholder for future LLM-based classification).

### How it is implemented

- G1 vector mode uses `mock_ai_service.get_similar_publications` to simulate vector hits; asserts DOI intersection and score attachment.
- G1 rules mode needs no AI mock — uses direct title matching.
- G2 uses simple dict lists with `organization_id` fields.
- G3 constructs publication dicts with `authors`/`organizations` arrays.
- G4 creates `PublicationWithAbstract` instances and checks the `EvidencePack` mode field.
- G6 tests the stub placeholder returning `ThemeDistribution` with empty entries.

### Value it adds

- **Documents the topic-filtering contract**: G1 is the gatekeeper that determines which publications reach the LLM when a topic is active — regressions here directly affect answer relevance.
- **Protects external-collaboration scoping**: incorrect filtering would include internal colleagues as "external" partners.
- **Validates aggregation correctness**: the ranked partner list feeds the prompt directly; ordering/counting bugs produce misleading output.
- **Locks in the evidence threshold behavior**: the titles-only optimization for large publication sets prevents token overflow.

### Coverage assessment

**Rating: Good — all steps exercised; G1 has strongest coverage.**

| Step | Coverage |
|------|----------|
| G1 (filter by subject) | Good (vector, rules, empty, llm_batch error) |
| G2 (external scope) | Good (filter, missing anchor, error) |
| G3 (aggregate partners) | Good (person + org dimensions) |
| G4 (evidence pack) | Good (above + below threshold) |
| G6 (theme classification) | Minimal (stub behavior only) |
| G1 partial vector intersection | Good |
| G3 duplicate authors per publication | Good |
| G4 exact threshold | Good (`test_at_exact_threshold_includes_abstracts`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/g_topic.py` | 88.1% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestG1FilterPublicationsBySubject` (5): vector intersect, rules, empty, partial intersect, llm_batch error
- `TestG2FilterToExternalCollaborationScope` (3)
- `TestG3AggregatePartnersFromPublications` (3)
- `TestG4SelectEvidencePackForSubjectMining` (3): above/below/**exact** threshold
- `TestG6ClassifyPublicationsIntoStrategicThemes` (1)

**Total: 15 tests.**

