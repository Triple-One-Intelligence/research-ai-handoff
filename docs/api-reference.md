<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# API Reference

All endpoints are served under `/api` via the Caddy reverse proxy.
Interactive docs at `/api/docs`.

---

## GET /health

```json
{"status": "ok", "service": "Research-AI API", "time": "..."}
```

---

## GET /ready

Probes Neo4j and Ollama. Returns 200 if both are up, 503 otherwise.

```json
{
  "status": "ok|degraded",
  "service": "Research-AI API",
  "time": "...",
  "dependencies": {"neo4j": "ok|unavailable", "ai_service": "ok|unavailable"}
}
```

---

## GET /autocomplete

| Param | Type | Required | Default |
| --- | --- | --- | --- |
| `query` | str | yes | — |
| `limit` | int | no | 10 (1–100) |

```json
{"suggestions": [{"id": "string", "type": "person|organization", "name": "string"}]}
```

Errors: 400 (query < 2 chars), 503 (Neo4j down), 500

---

## GET /entity

Returns the display label for an entity as plain text.

| Param | Type | Required |
| --- | --- | --- |
| `entity_id` | str | yes |
| `entity_type` | `person\|organization` | yes |

Errors: 404 (not found), 500

---

## GET /connections/entity

Returns all collections in a single request on initial page load.

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `max_publications` | int | 50 (1–200) |
| `max_collaborators` | int | 50 (1–200) |
| `max_organizations` | int | 50 (1–200) |
| `max_members` | int | 50 (1–200) |
| `sort_collaborators` | `name_asc\|name_desc` | `name_asc` |
| `sort_publications` | `year_desc\|year_asc\|title_asc\|title_desc` | `year_desc` |
| `sort_organizations` | `name_asc\|name_desc` | `name_asc` |
| `sort_members` | `name_asc\|name_desc` | `name_asc` |
| `publication_year_from` | int | — |
| `publication_year_to` | int | — |

```json
{
  "entity_id": "string",
  "entity_type": "person",
  "collaborators": [{"author_id": "string", "name": "string"}],
  "publications": [{"doi": "string", "title": "string|null", "year": 2024, "category": "string|null", "versions": []}],
  "organizations": [{"organization_id": "string", "name": "string"}],
  "members": [{"author_id": "string", "name": "string"}],
  "collaborators_cursor": "string|null",
  "publications_cursor": "string|null",
  "organizations_cursor": "string|null",
  "members_cursor": "string|null"
}
```

`members` is always `[]` for persons. `collaborators` is always `[]` for organizations.

---

## GET /connections/highlights

Returns the most notable connections for an entity for use in AI prompt context.

| Param | Type | Required |
| --- | --- | --- |
| `entity_id` | str | yes |
| `entity_type` | `person\|organization` | yes |

```json
{
  "organizations": [{"organization_id": "string", "name": "string"}],
  "people": [{"author_id": "string", "name": "string"}]
}
```

---

## GET /connections/counts

Returns capped section sizes for badge display (avoids full enumeration for large entities).

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `publication_year_from` | int | — |
| `publication_year_to` | int | — |
| `people_name_filter` | str | — |
| `publications_title_filter` | str | — |
| `organizations_name_filter` | str | — |

```json
{"entity_id": "...", "entity_type": "...", "collaborators": 12, "publications": 47, "organizations": 3, "members": 0}
```

---

## GET /connections/publication

Returns full details for a single publication by DOI.

| Param | Type | Required |
| --- | --- | --- |
| `doi` | str | yes |

```json
{"doi": "...", "title": "string|null", "year": 2024, "category": "string|null", "abstract": "string|null", "authors": [{"author_id": "string", "name": "string"}]}
```

Errors: 404 (DOI not found), 500

---

## GET /connections/collaborators

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `limit` | int | 50 (1–200) |
| `cursor` | str | — |
| `sort` | `name_asc\|name_desc` | `name_asc` |
| `name_filter` | str | — |
| `internal` | bool | — (both) |

`internal=true` returns only UU-affiliated collaborators; `internal=false` returns only external.

```json
{"entity_id": "...", "entity_type": "...", "collaborators": [...], "cursor": "string|null"}
```

---

## GET /connections/publications

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `limit` | int | 50 (1–200) |
| `cursor` | str | — |
| `sort` | `year_desc\|year_asc\|title_asc\|title_desc` | `year_desc` |
| `publication_year_from` | int | — |
| `publication_year_to` | int | — |
| `title_filter` | str | — |

```json
{"entity_id": "...", "entity_type": "...", "publications": [...], "cursor": "string|null"}
```

---

## GET /connections/organizations

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `limit` | int | 50 (1–200) |
| `cursor` | str | — |
| `sort` | `name_asc\|name_desc` | `name_asc` |
| `name_filter` | str | — |
| `internal` | bool | — (both) |

```json
{"entity_id": "...", "entity_type": "...", "organizations": [...], "cursor": "string|null"}
```

---

## GET /connections/members

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `limit` | int | 50 (1–200) |
| `cursor` | str | — |
| `sort` | `name_asc\|name_desc` | `name_asc` |
| `name_filter` | str | — |

```json
{"entity_id": "...", "entity_type": "...", "members": [...], "cursor": "string|null"}
```

---

## GET /entity/info

Returns profile info for a person: departments, affiliation, ORCID, OpenAlex id, etc.

| Param | Type | Required |
| --- | --- | --- |
| `entity_id` | str | yes |
| `entity_type` | `person` | yes (must be `person`) |

```json
{
  "author_id": "string",
  "name": "string",
  "departments": ["string"],
  "is_uu": true,
  "organization": "string|null",
  "orcid": "string|null",
  "openalex_id": "string|null",
  "name_variant": "string|null",
  "n_outputs": 42,
  "scopus_id": "string|null",
  "isni": "string|null",
  "affiliations": [{"name": "string", "start": "string|null", "end": "string|null", "current": true, "is_uu": true}]
}
```

Errors: 422 (entity_type ≠ person), 404 (not found), 500

---

## GET /entity/orginfo

Returns minimal info for an organization: display name and UU flag.

| Param | Type | Required |
| --- | --- | --- |
| `entity_id` | str | yes |

```json
{"name": "string", "is_uu": true}
```

Errors: 404 (not found), 500

---

## GET /models

Returns chat models available in Ollama (excluding the embedding model), with a `supports_thinking` flag per model.

```json
[{"name": "gemma4:26b", "supports_thinking": true}, ...]
```

---

## GET /config

Returns frontend-relevant deployment flags (no secrets).

```json
{"demo_mode": false, "harvesting": false}
```

`demo_mode` enables the model picker, thinking toggle, and debug-panel switch in the UI header.
`harvesting` switches the UI to a "database offline" banner.

---

## POST /pipeline/{prompt_type}

Streams LLM output as Server-Sent Events.

**prompt_type values:**

| Value | Person | Organization | Topic required |
| --- | --- | --- | --- |
| `laymanSummary` | ✓ | ✓ | — |
| `cv` | ✓ | — | — |
| `topOrganizations` | ✓ | ✓ | — |
| `topCollaborators` | ✓ | ✓ | — |
| `recentPublications` | ✓ | ✓ | — |
| `recentPublicationsByTopic` | ✓ | ✓ | optional |
| `outputMatchingOnSubject` | ✓ | ✓ | required |
| `topResearchTopics` | ✓ | ✓ | required |
| `topExternalCollaborationsOnSubject` | ✓ | ✓ | required |
| `externalCollaborationPartners` | ✓ | ✓ | — |
| `topicExperts` | — | ✓ | required |

**Request body:**

```json
{
  "entity": {"id": "string", "type": "person|organization", "label": "string"},
  "language": "en",
  "topic": "string"
}
```

`language`: `"en"` (default) or `"nl"`. `topic`: free-text subject for topic-focused pipelines.

**SSE stream:**

```
data: {"token": "..."}\n\n   ← repeated for each token (phase 1: full answer)
data: {"phase_change": true}\n\n
data: {"token": "..."}\n\n   ← repeated for each token (phase 2: short summary, narrative pipelines only)
data: [DONE]\n\n
```

On error: `data: {"error": "..."}\n\n` followed by `data: [DONE]\n\n`

Errors: 422 (unknown pipeline type), 400 (cv on non-person; topicExperts on non-org or without topic), 503 (retrieval failed)
