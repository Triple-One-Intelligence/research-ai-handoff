## `test_ranked_pipelines.py`

Source: `api/tests/unit/pipelines/pipelines/test_ranked_pipelines.py`

### What it tests

End-to-end `build_user_prompt` tests for the ranked-list pipelines — `TopOrganizationsPipeline`, `TopCollaboratorsPipeline`, and `ExternalCollaborationPartnersPipeline`:

#### `TopOrganizationsPipeline`

- Person entity: uses `get_person_collab_organizations`, formats numbered list with "shared publications" metric.
- Organization entity: uses `get_org_related_orgs_ranked`, formats with "shared members" metric.
- Empty result set: produces fallback sentence ("No collaborating organizations found.").

#### `TopCollaboratorsPipeline`

- Person entity: uses `get_person_collaborators_ranked`, formats person names with "shared publications".
- Organization entity: uses `get_org_external_collaborators_ranked`.

#### `ExternalCollaborationPartnersPipeline`

- Organization entity: uses external collaborators repo method; populates `state.entity_mentions` with person references.
- Person entity with global topic ranking: embeds own publications, queries global vectors, resolves author roots, filters internal colleagues, produces ranked list with "topic match score"; populates `state.entity_mentions`.
- Person entity with no publications: uses fallback text, empty entity mentions.
- Person entity with only internal candidates: all vector-found authors are internal → fallback text.

### How it is implemented

- Full pipeline instantiation with three mock dependencies.
- Calls `build_user_prompt` and asserts on formatted output strings (numbered entries, metric suffixes, headers).
- Verifies `state.entity_mentions` contains expected ID/type/label triples (used by frontend for entity linking).
- Uses `mock_publications_repo.find_similar_by_vector_global` and `find_author_roots_for_dois` for the person-entity external-partners path.
- Uses `mock_connections.get_person_ids_in_own_orgs` to simulate internal-colleague filtering.

### Value it adds

- **Validates entity-type routing**: person and org use entirely different repository methods; tests catch accidental swaps.
- **Locks in entity_mentions contract**: the frontend uses these mentions for click-through navigation; wrong structure breaks the UI.
- **Documents the external-partners discovery flow**: the most complex ranked pipeline (global vector → author roots → internal filter → ranked output) is fully exercised.
- **Protects fallback behavior**: empty or all-internal scenarios must produce a safe, informative fallback rather than an error.

### Coverage assessment

**Rating: Strong — covers all entity types and edge paths.**

| Pipeline | Person | Org | Empty/Fallback |
|----------|:---:|:---:|:---:|
| TopOrganizations | Tested | Tested | Tested |
| TopCollaborators | Tested | Tested | — |
| ExternalPartners | Tested (happy + fallback × 2) | Tested | Tested |
| TopCollaborators empty fallback | Good |
| Ranked ordering in prompt | Good (`test_ranked_list_ordering_descending`) |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/pipelines/top_orgs.py` | 100.0% |
| `app/pipelines/pipelines/top_collaborators.py` | 100.0% |
| `app/pipelines/pipelines/external_partners.py` | 90.2% |
| `app/pipelines/pipelines/ranked_graph_list_pipeline.py` | 95.0% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestTopOrganizationsPipeline` (4 async): incl. large list trimmed to `RANKED_LIST_CONTEXT_MAX_ROWS`
- `TestTopCollaboratorsPipeline` (4 async): incl. empty fallback + ordering
- `TestExternalCollaborationPartnersPipeline` (5 async): org repo method, global topic ranking, internal-only fallback

**Total: 13 tests.**

