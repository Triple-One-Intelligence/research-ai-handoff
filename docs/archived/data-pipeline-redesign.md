<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Data pipeline redesign — raw layer + purpose-built graph

**Status:** implemented (2026-06). The bronze raw store, silver chain and typed
Neo4j graph described below are live; `docs/harvest-pipeline.md` and
`docs/install-new-server.md` document the operational flow. Kept as the design
rationale.

## Why

Today the harvest goes straight from external APIs into a Neo4j graph that
mirrors ricgraph's *generic* schema (everything is a `RicgraphNode`
distinguished only by a string `name`, identity stitched together by a
parallel union-find at write time). Two problems:

1. **Nothing raw is kept.** Every re-run re-hits Pure/OpenAlex/RSD/Yoda/ORCID
   and re-computes every GPU embedding. We can't cheaply rebuild the graph a
   different way, and we can't reproduce a past graph.
2. **The schema is optimised for graph-browsing (ricgraph), not for our
   frontend** (expert finding, semantic retrieval, profile lookup). Identity
   resolution lives in the parallel write path — the source of the
   person-roots multithread deadlock and run-to-run non-determinism.

Decision: **demote ricgraph to a harvest source + normalisation library**, not
a schema we must match. Capture everything raw, then build a query-optimised
graph offline and iterate freely.

## Principles

- **Raw capture is decoupled from graph shape.** The deterministic inputs
  (Pure, OpenAlex, RSD, Yoda, then the ORCID records for whatever ORCIDs those
  surface) and the embeddings (deterministic given the same abstracts) are
  stored verbatim, once.
- **Rebuilds are free.** Re-shaping the database, re-running dedup, changing
  post-processing must cost **no** API calls and **no** GPU — read from the raw
  layer.
- **Identity resolution is offline, deterministic, and measurable** — not in
  the concurrent write path.
- **Disk is cheap; time is not.** Storing all returns + embeddings is fine; the
  goal is to never pay the *time* of re-harvest/re-embed again.

## Layers (medallion)

| Layer | Contents | Format |
|-------|----------|--------|
| **Bronze** | every API response, every ORCID record, every embedding — verbatim, immutable | content-addressed blobs |
| **Silver** | normalised per-source records (the rows we already build) | Parquet per source |
| **Gold** | the query-optimised graph the API/frontend reads | typed Neo4j (or pgvector — see below) |

The graph is a **projection** of bronze→silver. Throw it away and rebuild any
time, any shape.

### Bronze: raw API + ORCID cache

- Key each fetch by `sha256(source + endpoint + sorted-params)`; store the raw
  JSON. The `fetcher` (and the ORCID enrichment client) check the store first;
  on miss, fetch + write. `--refresh` forces re-fetch. Default TTL = infinite
  (day-old data is fine).
- ORCID is the canonical example: the *set* of ORCIDs is whatever Pure/OpenAlex
  surface, so it's deterministic. Fetch each `pub.orcid.org/.../record` **once**,
  store raw, add a timeout (the missing timeout is what hung the last run).
  Then all dedup/affiliation/bio extraction runs over the raw copy — re-tune it
  as often as we like, no re-requests.
- Backing store: SQLite with a blob column (transactional, one file) is the
  simplest start; can move to a blob dir + manifest later.

### Bronze: embedding cache

- Key by `sha256(model + text)`. The embedder checks before calling Ollama.
- A re-harvest / re-shape with the same abstracts costs **zero** GPU.
- Store: Parquet (or `np.memmap`) keyed by hash. (There's already an in-memory
  query-time embed cache in `services/ai.py`; this is the durable, harvest-time
  twin.)

## Removed: BigQuery

The BigQuery ORCID dump + reverse-match path is **dropped**. Evidence: it never
ran the last harvest (`ORCID_BQ_PROJECT` was empty → silent fallback to the
ORCID API crawl, which hung), and reverse-match had **0** candidate roots to
work on anyway (no person-root had DOIs-without-an-ORCID). Removing:
`orcid_dump_enrich.py`, `orcid_reverse_match.py`, the `orcid_dump_enabled()`
branch in `harvest_full.py`, `ORCID_BQ_*` config, the `bq-key.json` mount, the
`google-cloud-bigquery` dep, and the BQ-centric `A10-handoff.md`.

**Kept:** ORCID API enrichment (external IDs → dedup, affiliations + bios →
profile embeddings) — now bronze-cached + timeout'd as above.

## Purpose-built schema (Gold)

Replace the single `RicgraphNode {name:"..."}` model with **real labels and
relationship types**:

- Nodes: `Person`, `Publication`, `Organization`, `Topic`, (identifiers as
  `Person` properties, not separate nodes, where 1:1).
- Edges: `AUTHORED`, `AFFILIATED_WITH`, `CO_AUTHORED`, `HAS_TOPIC`,
  `PART_OF` (org hierarchy) — typed, so traversals don't filter on a string
  `name` and don't bounce through identifier hub-nodes.

Why it's faster + more accurate for the endpoint: label + rel-type lookups use
native indexes; expert-finding / profile queries get shorter, typed paths;
`Person` is first-class with a stable id instead of a union-find artefact.

### Offline entity resolution

Build person clusters from the silver layer deterministically (sort identifiers,
resolve, emit one `Person` per cluster), then write the graph in **one pass**.
This removes the concurrent-merge deadlock entirely.

**Safety net:** because ricgraph is still installed, run its serial
`get_or_create_personroot_node()` on the same silver data as a reference oracle
and **diff** our clusters against it — turns "are we worse than ricgraph?" into
a test we run on every change, not an opinion.

## Open question: Neo4j vs Postgres+pgvector

Worth a spike. Co-locating the vector index with structured filters (year, org,
internal flag) in pgvector usually beats Neo4j's vector index on the
accuracy-critical HyDE retrieval path, and recursive CTEs may cover our
(shallow) graph traversals — potentially dropping Neo4j entirely. Decide after
the bronze layer exists, since then we can prototype both from the same data for
free.

## Retrieval accuracy (later, unlocked by bronze)

Cheap to experiment once embeddings are cached: hybrid retrieval (dense HyDE +
BM25, RRF-fused), a cross-encoder reranker over top-k, multi-sample HyDE,
profile embeddings for ORCID-independent expert finding, and an eval harness
(recall@k / MRR over a small gold set) so accuracy is measurable.

## Sequencing

1. Kill the hung harvest; remove the BigQuery path.
2. Add the bronze cache to `fetcher` + `embedder` + the ORCID client (+ ORCID
   timeout). Run one harvest to populate bronze.
3. Export silver (normalised Parquet per source).
4. Prototype the typed-schema rebuild from silver; diff ER against ricgraph
   serial.
5. (Spike) pgvector vs Neo4j for the gold layer.
6. Wire API + frontend to the typed schema; then iterate retrieval accuracy.
