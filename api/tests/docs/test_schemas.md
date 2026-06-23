## `test_schemas.py`

Source: `api/tests/unit/utils_tests/test_schemas.py`

### What it tests

Pydantic model validation and serialization for core API schema objects:

- **Entity schemas** (`app.schemas.entities`):
  - `Person`: requires `author_id` and `name`
  - `Organization`: requires `organization_id` and `name`
  - `Publication`: minimal vs full payload acceptance, including `versions`
  - `Suggestions` / `AutocompleteSuggestion`: list behavior and serialization shape
- **Connections schema** (`app.schemas.connections.Connections`):
  - required top-level fields (`entity_id`, `entity_type`) and collection typing
  - membership list support for organization entities
- **AI schema** (`app.schemas.ai.EntityRef`):
  - accepts only allowed entity types (`person`, `organization`)
  - rejects invalid or missing required fields

### How it is implemented

- Uses `pydantic.ValidationError` assertions for missing/invalid fields.
- Uses `.model_dump()` to validate output serialization for nested suggestion objects.
- Uses small inline instances to keep tests focused on schema constraints rather than behavior.

### Value it adds

- **Prevents breaking API contract changes**: schema field requirements and allowed values are the backbone of request/response validation.
- **Catches accidental tightening/loosening**: refactors to Pydantic models can unintentionally change required fields or accepted types.
- **Ensures predictable JSON output**: especially important for frontend consumption and cursor/pagination workflows.

### Coverage assessment

**Rating: Good for core models — does not cover all schema modules.**

| Schema | Coverage |
|--------|----------|
| `Person`, `Organization`, `Publication`, `Suggestions` | Good |
| `Connections`, `EntityRef` | Good |
| `app.schemas.ai.PipelineRequest` | Good — see also `test_hyde_and_filters.py` |
| `PipelineRequest`, `HighlightsResponse`, `ConnectionsCountsResponse` | Good |
| `PersonInfo` | Good — optional fields, `is_uu` / external org |
| Response wrappers (`CollaboratorsResponse`, `PublicationsResponse`) | Good — page fields + nested lists |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/schemas/entities.py` | 100.0% |
| `app/schemas/connections.py` | 100.0% |
| `app/schemas/ai.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestPerson` (2), `TestOrganization` (2), `TestSuggestions` (3)
- `TestConnections` (4), `TestPublication` (3), `TestEntityRef` (2)
- `TestPipelineRequest` (2), `TestHighlightsAndCounts` (2)
- `TestPersonInfo` (2), `TestPaginatedResponses` (2), `TestMemberVsPerson` (1)

**Total: 25 tests.**

