# New database architecture

**Status:** live (2026-06). This is the database that replaced Ricgraph. For *why*
we switched, see [`why-we-left-ricgraph.md`](why-we-left-ricgraph.md). This
document is the high-level map; the detailed specs are linked inline.

## Shape: a medallion pipeline

The system is three layers. Raw capture is fully decoupled from graph shape, so
the graph is a disposable projection that can be rebuilt at any time.

```
External APIs (Pure, OpenAlex, RSD, Yoda, UU-staff, ORCID, ROR)
  │  harvest (once)
  ▼
BRONZE   raw, immutable, content-addressed: every API response + every embedding
  │  silver chain (DuckDB SQL + one Python graph step), no network, no GPU re-spend
  ▼
SILVER   normalised per-source records  ->  deduped/merged gold node & edge tables
  │  neo4j-admin import (parallel bulk load, minutes)
  ▼
GOLD     typed Neo4j graph the API and frontend query
```

| Layer | Contents | Store |
|-------|----------|-------|
| **Bronze** | every API response and ORCID record, every GPU embedding, verbatim | `bronze.sqlite`, content-addressed blobs |
| **Silver** | normalised per-source rows, then clean deduped node/edge tables | DuckDB staging + Parquet/CSV "gold tables" |
| **Gold** | the query-optimised typed graph | Neo4j |

Detailed layer specs: [`bronze-layer-spec.md`](bronze-layer-spec.md),
[`assembly-and-pipeline-quality.md`](assembly-and-pipeline-quality.md),
[`data-pipeline-redesign.md`](archived/data-pipeline-redesign.md) (original design
rationale).

## Bronze: capture once

Each fetch is keyed by `sha256(source + endpoint + sorted-params)` and stored
verbatim; the fetcher checks the store before hitting the network. Embeddings are
keyed by `sha256(model + text)`. The guarantee: re-harvesting or re-shaping with
the same inputs costs **no** API calls and **no** GPU. `--refresh` forces a
re-fetch. Harvesters live in `api/app/scripts/harvesters/`.

Source roles (decided, not up for relitigation):

- **Pure** is the authoritative UU backbone (staff, bibliographic record, types).
- **OpenAlex** is enrichment (abstracts, topics, venues, external people/orgs).
  "Extra, not truth backbone."
- **ORCID / Yoda / RSD / ROR** enrich existing entities; they never create
  duplicate identities.

## Silver: build the graph offline

All the heavy work happens here, in a columnar multi-core engine (DuckDB) plus one
small Python graph step, *before* Neo4j sees anything. The single entry point is:

```bash
cd api && PYTHONPATH=. python3 -m app.scripts.silver.run_all [--skip-embed]
```

which runs `extract -> cluster -> build -> validate -> embed -> export_neo4j`
(`api/app/scripts/silver/`):

1. **extract** — flatten bronze JSON into per-source staging rows.
2. **cluster** — person identity resolution. Emit candidate merge pairs in SQL
   (ORCID-exact, shared-Scopus, plus a fuzzy rule of surname-exact + first-initial
   + ≥2 shared DOIs, with a veto on conflicting strong IDs), then run one
   `connected_components` pass to assign a canonical person id per cluster.
   Deterministic, single pass, validated at precision ≈ 99.4%.
3. **build** — deduped gold node and edge tables (publications grouped by
   normalised DOI with source precedence, orgs by ROR, edges derived by join).
4. **validate** — node/edge counts, orphan rate, and a regression diff of person
   clusters. Exits non-zero on failure, aborting the run.
5. **embed** — join cached embeddings onto outputs; only the delta is re-embedded
   (bronze makes that free).
6. **export_neo4j** — write CSVs for the bulk importer.

Then load Neo4j: `sudo bash scripts/import_neo4j_staging.sh`. Because identity
resolution is finished before this point, the import is a one-shot parallel bulk
load (minutes), and the old concurrent-`MERGE` deadlock cannot occur.

## Gold: the typed Neo4j schema

Full reference: [`neo4j-target-schema.md`](neo4j-target-schema.md). Cheat-sheet:

**Nodes**

- `(:Person {id, name, display_name, orcid, scopus_id, isni, dai, pure_uuid,
  oa_ids[], is_uu_staff, n_outputs, sources})` — `id` is the canonical cluster
  representative (`pure:<uuid>` or `oa:<author_id>`).
- `(:ResearchOutput:Publication|Dataset|Software {id, doi, title, year, type,
  is_research_output, abstract, has_abstract, venue, embedding[1024],
  weak_embedding, sources})` — `id` is the normalised DOI when present. `type` is
  the unified 16-value vocab (see
  [`output-type-crosswalk.md`](output-type-crosswalk.md)). **Filter
  rankings/retrieval on `is_research_output`** unless showing a full CV.
- `(:Organization {id, name, ror, org_type, country, city, is_uu, sources})`.
- `(:Topic {id, name, level})` — `level` ∈ topic/subfield/field/domain, tree via
  `SUBFIELD_OF`.

**Edges** (stored once, traversed both directions): `AUTHORED {seq, corresponding,
position}`, `CO_AUTHORED {n_outputs, last_year}` (consortium papers >50 authors
excluded), `AFFILIATED_WITH {from, to, current, n_works, source}`, `PART_OF`,
`HAS_TOPIC {score}`, `SUBFIELD_OF`.

**Indexes:** unique constraint on every `id`; range on `orcid/doi/year/type/ror`;
fulltext `person_name`, `org_name`, `output_text`; vector `output_embedding`
(1024-d cosine).

Approximate size: ~387k `:ResearchOutput`, ~381k `:Person`, ~30k `:Organization`,
4.2k `:Topic`; `AUTHORED` 1.5M, `CO_AUTHORED` 3.4M, `AFFILIATED_WITH` 709k,
`PART_OF` 13.8k, `HAS_TOPIC` 192k.

## How the API uses it

The query layer (`api/app/repositories/cypher/`) is rewritten to this typed
schema. Representative wins:

- **Collaborators** — `(:Person)-[c:CO_AUTHORED]-(:Person)` ordered by
  `c.n_outputs`, one hop (was a 2-hop `person -> DOI -> person` plus a ranking
  block).
- **Top topics** — aggregate `HAS_TOPIC` edges (was LLM topic mining).
- **Semantic search** — `db.index.vector.queryNodes('output_embedding', k, $vec)`,
  optionally RRF-fused with the `output_text` fulltext index (hybrid retrieval).
- **Expert finding** —
  `(:Topic)<-[:HAS_TOPIC]-(:ResearchOutput)<-[:AUTHORED]-(:Person {is_uu_staff})`,
  scoped to a sub-unit through `PART_OF`.

Per-pipeline detail is in
[`assembly-and-pipeline-quality.md`](assembly-and-pipeline-quality.md) (Part B).

## AI model coupling

The stored `embedding` vectors are produced offline by the silver embed stage. The
API must embed queries with the **same** model (`EMBED_MODEL=qwen3-embedding:0.6b`)
or vector search silently returns meaningless results. Changing the embedder means
re-running the embed stage and re-importing, never just flipping the env var. Full
model rationale: [`model-decisions.md`](model-decisions.md).

## Re-running it

The whole loop is: re-harvest (refreshes bronze) -> `run_all` (rebuilds every
silver artifact deterministically; embedding is delta-only) ->
`import_neo4j_staging.sh`. Fresh-server setup:
[`install-new-server.md`](install-new-server.md).

## Known gaps

- **Abstract coverage is partial** (a known data gap; see
  [`assembly-and-pipeline-quality.md`](assembly-and-pipeline-quality.md)). It caps
  every vector-retrieval pipeline; Crossref / Semantic Scholar backfill is the
  single highest-impact quality lever.
- **`cited_by_count` not yet harvested** — needs a re-harvest for citation-ranked
  expert finding; an author-position proxy is available now.
- **Venue is a property, not a node** — revisit if venue-level queries appear.
