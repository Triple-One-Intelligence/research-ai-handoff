## `test_repositories.py`

Source: `api/tests/unit/repositories_tests/test_repositories.py`

### What it tests

Repository-layer behavior and query contracts for Neo4j access:

#### `AutocompleteRepository` (`app.repositories.autocomplete`)

- Returns rows from the driver session as-is for `search(...)`.
- Propagates Neo4j `ServiceUnavailable`.
- Wraps other exceptions into `AutocompleteError`.
- Validates the **Cypher ranking contract** embedded in `_AUTOCOMPLETE_CYPHER`:
  - uses a weighted relevance score (`relevanceScore`)
  - no longer uses the legacy bucket scoring order
  - deterministic tie-breakers (`hasComma`, `hasSpace`, name length, name asc)
  - token-boundary match outranks generic contains
  - full-query signals and first-token prefix signals are included
- Ensures ranking weights are passed as query parameters (from `settings`).
- Ensures deduped display-name selection in Cypher is explicit and deterministic.

#### `ConnectionsRepository` (`app.repositories.connections`)

- `_run()` wraps unexpected exceptions as `ConnectionsError`.
- Parameter forwarding contracts:
  - collaborators query uses `rootValue`
  - org members uses `entityId`
  - publications forward cursor + year bounds parameters with correct key names
- Confirms org publications query uses `$entityId` (not `$rootValue`) to guard a known naming inconsistency.
- Count methods forward `count_cap` and filter params (`name_filter`, `title_filter`) to the correct Cypher parameters.
- `get_person_own_org_values` — filters null values from the returned list; passes `personId`.
- `get_person_ids_in_own_orgs` — short-circuits without DB access when either candidate list or org list is empty; returns a set of internal IDs when populated.

#### `PublicationsRepository` (`app.repositories.publications`)

- `_run()` wraps unexpected exceptions as `PublicationsError`.
- `find_abstracts_by_doi([])` short-circuits without DB access.
- `find_abstracts_by_doi([...])` maps row list to a DOI→abstract dict.
- `find_similar_by_vector(...)`:
  - returns expected extracted fields
  - forwards `entityId`, `limit`, and `searchK` overfetch multiplier contract
  - uses different Cypher text for person vs organization entities
  - supports `fetch_limit` override
- `find_details_by_doi(doi)`:
  - returns `None` when not found
  - maps year to int and aggregates authors list
  - runs two queries and passes DOI to both
  - filters blank/`None` author names and strips UUID suffixes
- `find_similar_by_vector_global(...)`:
  - forwards `searchK` (with multiplier), `limit`, and `excludeDois` parameters
- `find_author_roots_for_dois(...)`:
  - short-circuits on empty input without DB access
  - returns raw rows from the driver

### How it is implemented

- Uses mock Neo4j driver/session objects that:
  - emulate `driver.session().__enter__/__exit__`
  - return a `result` object whose `.data()` returns test rows
  - support multi-call sequences (`_driver_multi`) to test multi-query methods
- Asserts on `session.run(...).kwargs` to validate exact parameter naming and mapping.
- Uses direct string assertions on the Cypher constants to enforce ordering/ranking contracts.

### Value it adds

- **Protects the database contract layer**: these tests catch breaking changes in Cypher, parameter names, or row shapes early.
- **Keeps ranking behavior stable**: autocomplete relevance is highly sensitive; tests enforce deterministic, explainable ordering.
- **Guards performance assumptions**: overfetch and limit behavior are codified, preventing accidental under/over-querying.
- **Reduces regression risk for refactors**: repository code can be reorganized without changing behavior as long as these contracts hold.

### Coverage assessment

**Rating: Strong for autocomplete and publications; good for connections including ranked helpers.**

| Repository | Coverage |
|------------|----------|
| `AutocompleteRepository` | Strong (Cypher ranking contract + params) |
| `ConnectionsRepository` | Good — list/count params, org helpers, **ranked** collaborator/org methods |
| `ConnectionsRepository` helpers | Good — `coerce_shared_pub_count`, sort/freeze helpers |
| `PublicationsRepository` | Good — vector search, details, abstracts, global vector, author roots |

| Method / area | Coverage |
|---------------|----------|
| `get_person_collaborators_ranked` / `get_org_external_collaborators_ranked` | Good — sort, slice, params |
| `get_person_collab_organizations` / `get_org_related_orgs_ranked` | Good — param forwarding |
| `get_organizations_for_author_ids` | Good — empty short-circuit + rows |
| `get_person_collaborators` with `name_filter` | Good — `nameFilter` forwarded |
| `find_details_by_doi` year coercion | Good — non-numeric year → `None` |
| `find_similar_by_vector_global` year filters | N/A — API has no year params on global search |
| `app.repositories.cypher.load` | Good — valid load + path traversal rejection (`test_cypher.py`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/repositories/autocomplete.py` | 100.0% |
| `app/repositories/connections.py` | 96.7% |
| `app/repositories/publications.py` | 87.3% |
| `app/repositories/cypher.py` | 100.0% |

_Percentages are for the whole unit suite, not this test module alone._

Companion: [`test_cypher.py`](../unit/repositories_tests/test_cypher.py) (2) — `cypher.load` security and valid file load.

### Test inventory

- `TestAutocompleteRepository` (11)
- `TestConnectionsRepository` (23+)
- `TestConnectionsHelpers` (7+ parametrized)
- `TestPublicationsRepository` (19+)
- `test_cypher.py` (2)

**Total: ~62 tests** (including parametrized rows).

