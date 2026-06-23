## `test_connections_utils.py`

Source: `api/tests/unit/utils_tests/test_connections_utils.py`

### What it tests

`app.services.connections` service-layer behavior between routers and repositories:

- **`validate_entity_type()`** — `person` / `organization` accepted; invalid types raise `InvalidEntityTypeError`.
- **List methods** — `get_collaborators`, `get_publications`, `get_organizations`, `get_members`: sort validation, cursor decode/extract wiring, entity-type branching (e.g. collaborators empty for org, members empty for person).
- **`get_connections()`** — async orchestration: structure for person/org, repo exception propagation, correct subcalls per entity type.
- **`get_counts()`** — `COUNT_CAP` capping (`count` + `capped` flag) for person and organization branches.
- **`get_highlights()`** — person (orgs + ranked collaborators) and organization (related orgs + members); filters rows missing names; invalid entity type.
- **`get_collaborators` `name_filter`** — forwarded to repository; default `None`.

### How it is implemented

- `_service()` builds `ConnectionsService` with mocked repository.
- `patch` on cursor helpers for decode/extract assertions.
- `pytest.mark.asyncio` for `get_connections` and `get_counts`.
- `TestGetCountsCapping` / `TestGetHighlights` / `TestGetCollaboratorsNameFilter` group related cases.

### Value it adds

- **Guards business logic routers depend on** — branching, caps, and highlight shaping.
- **Prevents pagination regressions** in cursor plumbing.
- **Documents highlight ID mapping** (e.g. org branch uses `organization_id=r["name"]`).

### Coverage assessment

**Rating: Strong for counts, highlights, list orchestration, sort validators, and publication/org filters.**

| Method | Coverage |
|--------|----------|
| `validate_entity_type` | Strong |
| `get_collaborators` / `get_publications` / `get_organizations` / `get_members` | Good |
| `get_connections` orchestration | Good |
| `get_counts` capping | Strong (zero, under cap, at cap; person vs org) |
| `get_highlights` | Strong (person/org, filters, empty, invalid type) |
| `validate_name_sort` / `validate_publications_sort` | Good — direct valid/invalid |
| `get_publications` title/year filters | Good — kwargs on repository mock |
| `get_organizations` `name_filter` | Good |
| `name_filter` on `get_collaborators` | Good |

Router-level filter forwarding: [`test_connections_endpoint.md`](test_connections_endpoint.md).

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/services/connections.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- Module-level (20): entity validation, list sorts/cursors, `get_connections` async cases
- `TestGetCountsCapping` (4): zero, under cap, at cap, organization
- `TestGetHighlights` (7): person/org happy paths, filters, empty, invalid type
- `TestValidateSorts` (2): name/publications sort valid and invalid
- `TestGetPublicationsFilters` (2): title and year kwargs forwarded
- `TestGetOrganizationsNameFilter` (1): name filter forwarded
- `TestGetCollaboratorsNameFilter` (2): filter forwarded, default None

**Total: 38 tests.**

