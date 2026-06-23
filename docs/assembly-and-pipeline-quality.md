<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Assembly (bronze → silver → Neo4j) + per-prompt quality review

Two parts:
- **A. The offline assembly layer** — do all dedup/merge *outside* Neo4j, then bulk-load.
- **B. Per-prompt review** — for each of the 11 pipelines: how the new DB serves it
  efficiently + truthfully, and how to make the answer more qualitative.

---

## A. Offline assembly ("silver") — everything heavy happens before Neo4j

**Why not in Neo4j:** Neo4j writes/`MERGE` are single-threaded and row-by-row with
locking — exactly what made person-roots slow/deadlock. Dedup, union-find, and edge
derivation are set/join operations: do them in a **columnar, multi-core engine**, emit
finished node/edge tables, and let Neo4j do only what it's good at — a one-shot bulk load.

**Stack:** **DuckDB** (zero-server, multi-threaded, reads the bronze SQLite/JSON directly,
SQL joins over millions of rows in seconds) + a little Python for the one graph-shaped
step (connected components). Output: Parquet/CSV → Neo4j `neo4j-admin database import`
(offline, parallel, the fast path) or batched `LOAD CSV` for incremental rebuilds.

```
bronze.sqlite (raw JSON)                    <- source of truth, never mutated
  │  flatten/normalize (DuckDB views over JSON)
  ▼
staging tables: src_person, src_pub, src_org, src_authorship,
                src_affiliation, src_topic, src_embed          <- 1 row per source record
  │  deterministic dedup + merge (DuckDB SQL + 1 union-find in Python)
  ▼
gold tables: node_person, node_output, node_org, node_topic,
             edge_authored, edge_affiliated, edge_co_authored,
             edge_has_topic, edge_part_of                      <- clean, deduped, keyed
  │  neo4j-admin import  (parallel bulk load)
  ▼
Neo4j  (throwaway projection; rebuildable any time, for free)
```

**The dedup/merge steps, all in DuckDB SQL except one:**

1. **Publications** — `GROUP BY normalize(doi)`; merge fields with a source-precedence
   rule (Pure = authoritative bibliographic record for UU; OpenAlex = abstract, topics,
   citations; Yoda/RSD add datasets/software). No-DOI outputs get a synthetic key
   `hash(lower(title)+year+first_author_surname)`; collisions measured before trusting.
2. **People** — emit candidate merge **pairs** with SQL:
   - ORCID-exact pairs, shared-Scopus pairs (gold);
   - fuzzy pairs = self-join on shared DOI with `surname-exact AND first-initial AND
     ≥2 shared DOIs` (+ veto: drop any pair whose two sides have *conflicting* ORCID/Scopus).
   Then the **one graph step**: `scipy.sparse.csgraph.connected_components` over the pair
   edge list → a `canonical_person_id` per cluster. Deterministic, single pass, multi-core.
   ORCID-API records then *enrich* each cluster (external ids, employment, works, other-names).
3. **Organizations** — `GROUP BY ror`; UU-internal units (no ROR) keyed by `pure_uuid`;
   build `edge_part_of` from Pure parents + OpenAlex/ROR lineage.
4. **Edges** — `edge_authored` from authorships; `edge_co_authored` = self-join authorships
   on shared output, `GROUP BY (a,b)` with `n_outputs` (computed once here, not in Neo4j);
   `edge_has_topic` from OpenAlex topics; `edge_affiliated` with periods.
5. **Embeddings** — join `src_embed` (text→vector) onto outputs by abstract text. Re-embed
   only the delta (bronze makes it free).
6. **Validate** before load — node/edge counts, orphan rate, and a **diff of person
   clusters vs the old person-roots** as a "not worse than before" oracle.

Result: Neo4j receives finished tables and does a parallel bulk import (minutes), never a
3-hour single-threaded `MERGE` crawl.

---

## B. Per-prompt review (11 pipelines)

For each: **Serves** (efficient path in the new schema) · **Truthful?** · **Improve quality**.

### 1. `laymanSummary` (person/org) — accessible synthesis
- **Serves:** `(:Person)-[:AUTHORED]->(:ResearchOutput)` for scope, then vector top-k on
  `embedding`; abstracts feed the LLM. One label + one edge + vector index.
- **Truthful:** grounded only in supplied abstracts + citations; canonical `name` removes
  the wrong-name-variant risk. Bounded by **abstract coverage (59%)**.
- **Improve:** embed `title+abstract+topics` (richer match); feed **OpenAlex topics** as
  the "pre-computed research areas" (truthful, no LLM topic invention); backfill abstracts.

### 2. `cv` (person) — academic CV
- **Serves:** `AUTHORED` (pubs w/ doi, year, venue, authors), `AFFILIATED_WITH` (current+past),
  `CO_AUTHORED` (collaborations). All 1-hop typed.
- **Truthful:** only emit DOIs that exist (dedup guarantees one node/paper); affiliations
  carry periods so "current vs past" is correct; authors from real `AUTHORED` edges.
- **Improve:** model **venue** (journal) so the `*<Venue>*` slot is filled truthfully
  instead of omitted; order "selected publications" by citation count (OpenAlex `cited_by`).

### 3. `topOrganizations` (org) — collaborating orgs ranked
- **Serves:** today a 2–3 hop `org→member→DOI→org` aggregate (`ranked_org_related_orgs`).
  New: precompute an org-collab weight, or one hop `member`→`CO_AUTHORED`→org rollup.
- **Truthful:** exact shared-pub/member counts; prompt already forbids inventing topics.
- **Improve:** add a recency-weighted variant ("who we work with *now*"); attach ROR
  country/type so the UI can split internal vs external partners.

### 4. `topCollaborators` (person) — collaborators ranked
- **Serves:** **the biggest win** — `(:Person)-[:CO_AUTHORED]-(:Person)` is **one hop with a
  precomputed `n_outputs`**, vs today's `person→DOI→person` 2-hop + FULL_NAME ranking block.
- **Truthful:** counts exact; canonical names (no `#uuid`/formatScore guessing).
- **Improve:** `CO_AUTHORED.last_year` enables "recent collaborators"; optional topic filter.

### 5. `recentPublications` (person/org) — newest pubs
- **Serves:** `AUTHORED` + `:ResearchOutput.year` range index, ORDER BY year. Fast.
- **Truthful:** **DOI-dedup removes the double-listing risk** (today the same paper from
  Pure+OA could appear twice); type/year straight from the node.
- **Improve:** `has_abstract` lets the UI show "summary available" honestly instead of
  "No abstract available" surprises.

### 6. `recentPublicationsByTopic` — topic-filtered recent pubs
- **Serves:** `(:Topic)<-[:HAS_TOPIC]-(:ResearchOutput)<-[:AUTHORED]-(p)` + year. Uses the
  **canonical OpenAlex topic** instead of a fuzzy vector guess.
- **Truthful:** topic membership is a real edge (98.5% coverage), not an embedding heuristic
  → far fewer false "matches."
- **Improve:** allow vector fallback only when the topic isn't in OpenAlex's taxonomy.

### 7. `outputMatchingOnSubject` — semantic publication search
- **Serves:** pure vector index on `embedding` → top-k. No traversal.
- **Truthful:** returns only real outputs; **capped by 59% abstract coverage** — papers
  without abstracts are invisible here.
- **Improve:** **hybrid retrieval** (vector + `output_text` BM25, RRF-fused) so exact-term
  matches aren't lost; abstract backfill; a reranker on the top-k.

### 8. `topResearchTopics` — top-5 research topics
- **Serves today:** LLM **mines** topics from publication batches (T1/T2 — several LLM calls,
  slow, can merge/rename/hallucinate topics).
- **New:** aggregate `HAS_TOPIC` over the person/org's outputs → rank by count/score. **One
  query, no LLM, deterministic.** *This is the biggest combined speed + truthfulness win.*
- **Improve:** keep an LLM pass only to write the one-line description, not to *choose* the
  topics; use the OpenAlex topic→field→domain tree for grouping.

### 9. `topExternalCollaborationsOnSubject` — external collabs on a subject
- **Serves today:** the prompt itself admits it's a **"temporary proxy until partner-level
  graph edges are wired"** — it matches publication titles to the subject, not real partners.
- **New:** `(:Person{is_uu})-[:CO_AUTHORED]-(ext:Person)` where `ext` authored outputs with
  `HAS_TOPIC`=subject → **real partner edges, ranked**. Directly removes the admitted hack.
- **Truthful:** goes from proxy to actual co-authorship evidence.

### 10. `externalCollaborationPartners` (org/person) — suggest partners
- **Serves:** external `CO_AUTHORED` ranked (existing partners) and/or vector topic-similarity
  to *non-collaborators* (suggested new partners) — both typed/indexed.
- **Truthful:** existing partners from real edges; suggestions clearly labelled as
  topic-similarity, not fabricated ties.
- **Improve:** ROR-enrich external people so "from Barcelona University" shows; exclude
  current co-authors from "suggested."

### 11. `topicExperts` — find an expert (structured table)
- **Serves:** `(:Topic)<-[:HAS_TOPIC]-(:ResearchOutput)<-[:AUTHORED]-(:Person{is_uu})`,
  optionally scoped to a sub-unit via `PART_OF` ("experts under this faculty"). Typed path,
  indexed.
- **Truthful:** expertise = real authored outputs on a real topic edge; `is_uu_staff` keeps
  it to our people.
- **Improve:** rank by `topic score × recency × output count`; surface their department via
  `AFFILIATED_WITH` so the UI shows *where* the expert sits.

---

## Cross-cutting quality levers (affect many prompts at once)
1. **Abstract coverage (59%)** — caps every vector pipeline (#1,#7,#10). Backfill via
   Crossref/Semantic-Scholar = the single highest-impact quality lever.
2. **OpenAlex topics instead of LLM topic-mining** (#6,#8,#11) — faster, deterministic,
   truthful; reserve the LLM for prose, not for choosing facts.
3. **Hybrid retrieval + reranker** (#7,#1) — vector ∪ BM25, then rerank top-k.
4. **Canonical names + DOI-dedup** (#3,#4,#5,#9) — removes wrong-variant and double-listing
   errors that currently leak into answers.
5. **Recency on `CO_AUTHORED`/`AFFILIATED_WITH`** (#2,#3,#4,#10) — "current" vs "ever."
6. **Provenance** — every answer can, in principle, show whether a fact came from Pure,
   OpenAlex, or a fuzzy merge.
