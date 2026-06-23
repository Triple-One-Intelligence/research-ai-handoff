# Why we left Ricgraph

**Status:** done (2026-06). Ricgraph is fully removed from the codebase. It is no
longer a runtime dependency, a harvester, a schema, or an installed library. This
document explains what Ricgraph was, why it held the product back, and what the
purpose-built database gives us instead. For *how* the replacement works, see
[`new-database-architecture.md`](new-database-architecture.md).

## What Ricgraph was for us

[Ricgraph](https://github.com/UtrechtUniversity/ricgraph) is a generic research
information graph. We originally used it for two things at once:

1. **A harvester** that pulled Pure / OpenAlex / RSD / Yoda into Neo4j.
2. **A graph schema** that our API and frontend queried directly.

Both jobs ran in the same write path, against one Neo4j instance, with no raw
copy of the source data kept anywhere.

## The problems

### 1. The schema was generic, not built for our questions

In Ricgraph everything is a single node label, `RicgraphNode`, distinguished only
by a string `name`, wired together with one generic `LINKS_TO` relationship.
Identity (which nodes are "the same person") is a parallel union-find of
`person-root` and `FULL_NAME` hub-nodes, with `#uuid` suffixes stitched on.

That shape is fine for open-ended graph *browsing*. It is wrong for what we
actually build: expert finding, semantic retrieval, profile lookup, collaborator
and topic rankings. Every query had to:

- filter on a string `name` field instead of using a real label/relationship-type
  index, and
- bounce through identifier hub-nodes and person-roots to answer even simple
  questions.

Concretely: "top collaborators of person X" was a `person -> DOI -> person`
two-hop traversal followed by a 100+ line ranking block that stripped `#uuid`
suffixes and guessed canonical names with a format score. The same paper could
appear twice (once from Pure, once from OpenAlex) because nothing deduplicated
on DOI, and a person could even show up as their own collaborator because of
duplicate person-roots.

### 2. Identity resolution lived in the concurrent write path

Ricgraph resolved identity *while writing* to Neo4j, with `MERGE` operations that
are single-threaded and row-by-row under lock. This was:

- **slow** — a multi-hour single-threaded crawl on every rebuild,
- **fragile** — the source of the person-roots multithread deadlock that hung
  harvests, and
- **non-deterministic** — run-to-run differences with no way to measure whether a
  change made identity resolution better or worse.

### 3. Nothing raw was kept, so every rebuild was expensive

The harvest went straight from external APIs into the graph. There was no stored
copy of the API responses or the GPU embeddings. Re-shaping the database, re-tuning
dedup, or reproducing a past graph meant re-hitting Pure / OpenAlex / RSD / Yoda /
ORCID and recomputing every embedding from scratch. Experimentation was gated on
hours of API calls and GPU time, so in practice it did not happen.

### 4. We were constrained by a schema we did not own

Because the API queried Ricgraph's shape directly, we could not change the data
model without fighting Ricgraph. New product features (real topic edges, typed
collaboration weights, a co-located vector index) had nowhere natural to live.

## The decision

**Demote Ricgraph from "the database" to nothing, and build a database we own.**

Capture every source response and every embedding once, in a raw immutable layer,
then build a query-optimised typed graph *offline* from that raw layer. The graph
becomes a disposable projection: throw it away and rebuild it any shape, any time,
for free (no API calls, no GPU). Identity resolution moves out of the write path
into a deterministic, measurable offline step.

This is the medallion (bronze / silver / gold) pipeline described in
[`new-database-architecture.md`](new-database-architecture.md).

## What we gained

### Pros of the new model

- **Typed graph, native indexes.** Real labels (`Person`, `ResearchOutput`,
  `Organization`, `Topic`) and real relationship types (`AUTHORED`,
  `CO_AUTHORED`, `AFFILIATED_WITH`, `PART_OF`, `HAS_TOPIC`, `SUBFIELD_OF`).
  Queries hit label + rel-type indexes instead of filtering on a string `name`,
  and traversals are short typed paths instead of bouncing through hub-nodes.
- **`Person` is first-class.** A stable canonical id per person, not a union-find
  artifact. No `#uuid` suffix stripping, no format-score name guessing.
- **DOI-level dedup.** One node per publication. The double-listing and
  self-collaborator errors are gone by construction.
- **Deterministic, measurable identity resolution.** Person clustering is an
  offline `connected_components` pass over candidate merge pairs. It is
  reproducible, runs in one pass, and was validated at precision ≈ 99.4%. We can
  diff any change against the previous clustering as a regression test, instead of
  arguing about it.
- **Free rebuilds and reproducibility.** The raw bronze layer means re-shaping the
  graph or re-tuning dedup costs zero API calls and zero GPU. We can reproduce a
  past graph and prototype alternatives from the same data.
- **Bulk load instead of a MERGE crawl.** Neo4j receives finished node/edge tables
  and does a parallel `neo4j-admin import` in minutes, never a multi-hour
  single-threaded write. The deadlock is structurally impossible now.
- **A schema we own.** Adding an edge type or a property is a change to our own
  pipeline, not a fight with an upstream generic model.

### Features that are now possible (and were not before)

These either could not be implemented on the Ricgraph schema, or existed only as
admitted hacks:

- **Real topic edges (`HAS_TOPIC`).** Top research topics are now a deterministic
  aggregation over canonical OpenAlex topics. Previously this was done by having
  the LLM *mine* topics out of publication batches over several slow calls that
  could merge, rename, or hallucinate topics. The new path is one query, no LLM,
  truthful. This is the single biggest combined speed + truthfulness win.
- **One-hop collaborator rankings.** `CO_AUTHORED` is materialized once per pair
  with a precomputed `n_outputs` count and a `last_year` recency field. "Top
  collaborators" is one hop and an `ORDER BY`, replacing the 2-hop +
  100-line ranking block. Recency-weighted ("who we work with *now*") variants are
  now trivial.
- **Real external-partner discovery.** `topExternalCollaborationsOnSubject` used to
  be, by its own prompt's admission, a "temporary proxy" that matched publication
  titles to a subject. It is now a real `(:Person{is_uu})-[:CO_AUTHORED]-(ext)`
  path filtered by topic. Proxy replaced by actual co-authorship evidence.
- **A co-located vector index for semantic search.** Embeddings live on
  `:ResearchOutput.embedding` (1024-d cosine) with a native Neo4j vector index,
  enabling hybrid retrieval (dense + BM25 RRF-fused) on the same nodes the
  structured filters use.
- **A durable embedding cache.** Re-harvest or re-shape with the same abstracts
  costs zero GPU. This is what makes retrieval experimentation (reranking,
  multi-sample HyDE, eval harnesses) affordable at all.
- **Organisation hierarchy rollups.** `PART_OF` gives sub-unit rollups (experts
  "under this faculty") and a clean internal/external split on `Organization.is_uu`,
  instead of name-string organisation nodes.
- **Honest provenance and quality signals.** Every node carries its `sources`;
  outputs carry `has_abstract` and `weak_embedding` so the UI can say "no abstract
  available" honestly and retrieval can down-weight title-only items. A unified
  16-value output-type vocabulary (see
  [`output-type-crosswalk.md`](output-type-crosswalk.md)) replaces source-specific
  type strings.
- **The full Pure record.** The new DB includes the ~156k legitimate no-DOI Pure
  outputs (books, reports, pre-2000 and Dutch-language work) that the old
  DOI-only graph dropped entirely.

## Validation

The switch was not taken on faith. A parity report
([`parity-report-new-database.md`](archived/parity-report-new-database.md)) compared the
deterministic graph context both systems feed the LLM, over a golden set of 5 UU
staff and 2 organisations. Every difference was either a deliberate improvement
(no-DOI outputs included, identity merging, sub-unit rollups, consortium-paper
exclusion) or a name-format artifact. No data loss was detected, and several
old-DB error classes (self-as-collaborator, double-listed papers) disappeared.

## Where Ricgraph's ideas survive

We kept what was good. The source-precedence philosophy (Pure as the
authoritative UU backbone, OpenAlex as enrichment) and Ricgraph's name
normalisation logic informed the silver dedup rules. During development,
Ricgraph's serial person-root resolution was used once as a *reference oracle* to
diff our clustering against. It is not part of the running system.
