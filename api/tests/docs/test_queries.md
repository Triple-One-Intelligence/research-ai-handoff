## `test_queries.py`

Source: `api/tests/unit/repositories_tests/test_queries.py`

### What it tests

The **Cypher query builder functions** in `app.repositories.queries`. This is a “contract test” suite for query assembly semantics:

- **Sort direction helpers**:
  - `_name_sort_ascending("name_asc" | "name_desc")` returns correct boolean.
- **Query assembly**:
  - `_assemble(...)` joins only non-empty parts and always appends a trailing newline.
- **Keyset pagination clauses**:
  - `_keyset_cursor(...)` uses the correct operator (`>` for asc, `<` for desc) and correct tie-breaker form.
  - `_keyset_order(...)` uses correct `ORDER BY` directions for both sort and id columns.
- **Publication cursor clauses**:
  - `_publications_cursor(sort)` differs between title modes and year modes.
  - Title modes must not reference `representativeSortYear`; year modes must.
  - Cursor operator usage and clause structure stay consistent across modes.
- **Publication ordering**:
  - `_publications_order(sort)` produces the correct `ORDER BY` list for title vs year modes.
- **Full query builder outputs**:
  - `person_collaborators_query`, `org_members_query`, `person_publications_query`, `org_publications_query`,
    `person_organizations_query`, `org_related_orgs_query` include:
    - the expected `MATCH` anchors (`rootValue` vs `entityId`)
    - correct cursor filtering fragments
    - correct `ORDER BY` fragments
    - and always end with `LIMIT $limit`
- **Count query filter contracts**:
  - count queries include the expected filter semantics:
    - people-name resolution pipeline exists for collaborator/member counts
    - org name filter uses lowercased `sortName`
    - publication title filter uses normalized title and contains semantics
  - `countCap` limiting is present to cap expensive count queries

### How it is implemented

- Uses string containment assertions on the generated Cypher text, rather than running Neo4j.
- Uses `pytest.mark.parametrize` across multiple sort modes to lock down operator/direction differences.
- Validates the presence of specific “contract fragments” that are easy to break during refactors.

### Value it adds

- **Guards correctness without needing Neo4j**: query assembly bugs are caught at unit-test speed.
- **Prevents pagination regressions**: keyset pagination depends on exact operator/direction semantics.
- **Stabilizes repository contracts**: repositories depend on specific parameter names and clause shapes; this suite catches drift early.

### Coverage assessment

**Rating: Strong for query-builder contracts — correct layer for Cypher logic.**

This module tests **generated Cypher text**, not execution. It complements `test_repositories.py` (params) and integration/smoke tests (real DB).

| Area | Coverage |
|------|----------|
| Keyset cursor/order helpers | Strong |
| Full query builders (6 list + 6 count) | Strong (fragment assertions) |
| Invalid sort strings at builder level | None (service layer validates) |
| Count query filter contracts | Good (parametrized) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/repositories/queries.py` | 98.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- 15+ module-level tests: sort direction, keyset operators, publication cursor modes, query builder fragments (list + count)
- Year filter clauses on `person_publications_query` / `org_publications_query`
- Invalid sort raises `AssertionError` with `unexpected PublicationsSort`

**Total: 18+ tests** (incl. parametrized matrix).

