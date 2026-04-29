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

## GET /connections/collaborators

| Param | Type | Default |
| --- | --- | --- |
| `entity_id` | str | required |
| `entity_type` | `person\|organization` | required |
| `limit` | int | 50 (1–200) |
| `cursor` | str | — |
| `sort` | `name_asc\|name_desc` | `name_asc` |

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

```json
{"entity_id": "...", "entity_type": "...", "members": [...], "cursor": "string|null"}
```

---

## POST /pipeline/{prompt_type}

Streams LLM output as Server-Sent Events.

**prompt_type values:**

| Value | Person | Organization |
| --- | --- | --- |
| `executiveSummary` | ✓ | ✓ |
| `laymanSummary` | ✓ | ✓ |
| `cv` | ✓ | — |
| `topOrganizations` | ✓ | ✓ |
| `topCollaborators` | ✓ | ✓ |
| `recentPublications` | ✓ | ✓ |

**Request body:**

```json
{"entity": {"id": "string", "type": "person", "label": "string"}, "language": "en"}
```

`language`: `"en"` (default) or `"nl"`

**SSE stream:**

```
data: {"token": "..."}\n\n   ← repeated for each token (phase 1: full answer)
data: {"phase_change": true}\n\n
data: {"token": "..."}\n\n   ← repeated for each token (phase 2: short summary)
data: [DONE]\n\n
```

On error: `data: {"error": "..."}\n\n` followed by `data: [DONE]\n\n`

Errors: 404 (unknown type), 400 (cv on non-person), 503 (retrieval failed)
