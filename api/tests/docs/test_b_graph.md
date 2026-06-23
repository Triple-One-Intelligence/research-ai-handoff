## `test_b_graph.py`

Source: `api/tests/unit/pipelines/steps/test_b_graph.py`

### What it tests

The B-series pipeline steps fetch and render graph-context metadata (affiliations, collaborators, related orgs, members) for inclusion in LLM prompts:

1. **B1a `FetchPersonAffiliations`** — Thin wrapper forwarding to `get_person_organizations`.
2. **B1b `FetchPersonTopCollaborators`** — Wrapper for `get_person_collaborators_ranked`.
3. **B1 `FetchPersonGraphContext`** — Facade composing B1a + B1b into a `PersonGraphContext` model.
4. **B2 `FetchOrganizationGraphContext`** — Facade composing `FetchOrganizationMembers` + `FetchOrganizationRelatedOrganizations` into an `OrganizationGraphContext` model.
5. **B3 `RenderGraphContextSections`** — Converts a `PersonGraphContext` or `OrganizationGraphContext` into formatted text sections suitable for prompt assembly:
   - person: renders "Known affiliations" and "Known top collaborators" sections
   - organization: renders "Known members" and related organizations
   - empty context returns `[]`

### How it is implemented

- Uses the shared `mock_connections` fixture for repository stubs.
- Instantiates step objects directly with injected mocks.
- Asserts on model types (`PersonGraphContext`, `OrganizationGraphContext`).
- Verifies rendered text contains expected labels and formatting (bullet items, parenthetical counts).

### Value it adds

- **Locks in the graph-context contract**: the rendered text is consumed verbatim by the LLM; formatting regressions (e.g., missing count suffix) directly degrade output quality.
- **Validates composition**: the facade pattern merges substep results; tests ensure both branches execute and populate the correct fields.
- **Protects empty-state behavior**: ensures the prompt does not contain orphaned headers when no graph data is available.

### Coverage assessment

**Rating: Good — happy paths and empty state covered for all steps.**

| Step | Coverage |
|------|----------|
| B1a (affiliations) | Minimal (passthrough smoke) |
| B1b (collaborators) | Minimal (passthrough smoke) |
| B1 (person context facade) | Good |
| B2 (org context facade) | Good |
| B3 (render sections) | Good (person, org, empty, many rows) |
| B2 partial composition | Good (members only, related empty) |

Uses shared fixtures from [`api/tests/unit/pipelines/conftest.py`](../../unit/pipelines/conftest.py).

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/steps/b_graph.py` | 98.9% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestB1aPersonAffiliations` (1), `TestB1bPersonTopCollaborators` (1)
- `TestB1PersonGraphContext` (1), `TestB2OrganizationGraphContext` (1)
- `TestB3RenderGraphContextSections` (5): person, org, empty, many rows, UUID suffix strip
- `TestB2PartialComposition` (1)

**Total: 10 tests.**

