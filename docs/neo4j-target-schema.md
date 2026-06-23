<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Proposal: purpose-built Neo4j schema for research-ai

**Status:** implemented (2026-06)
**Source of truth:** the bronze layer (Pure + OpenAlex + ORCID + Yoda + RSD).
The graph is a **throwaway projection** rebuilt offline from bronze, so we can
re-shape it for free without re-harvesting or re-embedding.

**Two goals, held together:**
1. **Truthful** — careful, deterministic merging; every fact carries provenance.
2. **Fast** — distinct node **labels** + typed **relationships** so Neo4j touches
   only what a query needs, instead of scanning one generic `LINKS_TO` edge and
   filtering on a `category` string (today's model).

---

## 0. TL;DR of what changes

| Before (legacy generic model) | Proposed |
|---|---|
| One generic node label, one `:LINKS_TO` edge | Real labels (`:Person`,`:Publication`,…) + typed edges (`:AUTHORED`,…) |
| Identifiers are **nodes** (`FULL_NAME`, `ORCID`, `OPENALEX_ID_PERS` …) — 787k name nodes alone | Identifiers are **properties** on `:Person` |
| Every query resolves `person-root` via `LINKS_TO`, then untangles `FULL_NAME`/`#uuid`/`formatScore` | `Person.name` is canonical; `Person.id` is the node |
| Publications are `DOI` identifier nodes | `:Publication {doi}` with the abstract + embedding on it |
| Orgs are `{category:'organization'}` | `:Organization {ror}` |
| Edges stored **both directions** (~7.5M redundant) | Edges stored **once**; Neo4j traverses both ways natively |
| Same paper duplicated across Pure/OA | One node, deduped by **DOI** |

Net effect on the queries we actually run (the 18 `.cypher` files): the
`person-root` hop and the `FULL_NAME` ranking dance disappear from **every** one
of them, and collaborator/expert lookups drop from 2–3 hops to 1.

---

## 1. The graph at a glance

```mermaid
graph LR
  P["(:Person)<br/>id · name · orcid<br/>scopus_id[] · openalex_ids[]<br/>is_uu_staff"]
  O["(:ResearchOutput)<br/>:Publication / :Dataset / :Software<br/>doi · title · abstract<br/>embedding · year · type"]
  ORG["(:Organization)<br/>ror · name · country<br/>is_uu"]
  T["(:Topic)<br/>openalex_topic_id · name"]

  P -- "AUTHORED {position}" --> O
  P -- "CO_AUTHORED {n_outputs,last_year}" --> P
  P -- "AFFILIATED_WITH {from,to,current}" --> ORG
  O -- "HAS_TOPIC {score}" --> T
  ORG -- "PART_OF" --> ORG
  T -- "SUBFIELD_OF" --> T
```

ASCII fallback:

```
            AUTHORED                         HAS_TOPIC
 (:Person) ───────────────▶ (:ResearchOutput) ─────────▶ (:Topic)
    │  ▲                          :Publication               │ SUBFIELD_OF
    │  │ CO_AUTHORED              :Dataset                    ▼
    │  └────(count)               :Software               (:Topic)
    │ AFFILIATED_WITH {from,to,current}
    ▼
 (:Organization) ──PART_OF──▶ (:Organization)   (faculty → dept → university)
```

---

## 2. Node labels & properties

### `:Person` — one node per real human
```
id            // canonical internal id
name          // canonical display name (no more FULL_NAME ranking)
name_variants []   // every observed form: "R.C.H. Vermeulen","Roel Vermeulen"
orcid         // gold identity key (single)
scopus_id     []   // 0..n
openalex_ids  []   // OpenAlex fragments one person into 1+ author ids
pure_uuid     // present iff in Pure
isni, researcher_id
is_uu_staff   // true = Pure-backed UU employee; false = external co-author
profile       // ORCID-derived: employment history, education, country (enrichment)
_sources      []   // ["pure","openalex","orcid"] — provenance
```

### `:ResearchOutput` (super-label) + `:Publication` / `:Dataset` / `:Software`
```
id            // canonical (doi when present, else synthetic title+year+author key)
doi           // normalized; the dedup key
title
abstract
embedding     // 1024-d, cosine (qwen3-embedding:0.6b) — on ResearchOutput
has_abstract  // bool — ~59% today; the retrievability flag
year, type, language, open_access
is_research_output  // bool — unified-type flag; default filter for rankings/retrieval
oa_id, pure_uuid    // source ids kept for trace
_sources []
```
`type` uses the **unified 16-value vocabulary** from
[`output-type-crosswalk.md`](output-type-crosswalk.md) (Pure wins on conflict;
OA `review` may upgrade a Pure `article`; validated 86.3 % direct agreement on
61,913 DOI-matched pairs).
Multi-label means `(:ResearchOutput:Publication)`: query *all outputs* via
`:ResearchOutput`, or a specific kind via `:Publication` / `:Dataset` / `:Software`.
The vector index lives on `:ResearchOutput` so HyDE retrieves across all kinds.

### `:Organization`
```
id            // ror when present, else pure_uuid
ror           // canonical join key across Pure/OpenAlex/ROR
name, name_variants[]
country, org_type   // education / company / funder / facility …
is_uu         // UU + its internal units
pure_uuid     // internal units (no ROR) carry this
_sources []
```

### `:Topic` (+ optional `:Field`/`:Domain` parents)
```
openalex_topic_id, name, field, domain
```

---

## 3. Relationships — typed, stored once, traversable both ways

> **Key clarification (your org-hierarchy question):** storing an edge in **one
> direction does not limit the UI to one direction.** A Neo4j relationship is
> stored as a doubly-linked record on *both* endpoint nodes, so traversing it
> "backwards" is exactly as fast as "forwards." The ~7.5M waste in today's graph
> comes from storing **two separate relationship records** (`a→b` *and* `b→a`)
> for the same fact — that is what we remove, not the ability to navigate both ways.

| Edge | Stored as | Both-way UI use |
|---|---|---|
| `:AUTHORED` | `Person → ResearchOutput` | "their papers" / "this paper's authors" |
| `:CO_AUTHORED {n_outputs,last_year}` | `Person → Person` (symmetric, stored once) | queried **undirected**: each person sees all collaborators |
| `:AFFILIATED_WITH {from,to,current}` | `Person → Organization` | "works at" / "members of this unit" |
| `:PART_OF` | `Organization → Organization` (child→parent) | **up:** dept → faculty → university · **down:** "what's under me" / find experts in sub-units |
| `:HAS_TOPIC {score}` | `ResearchOutput → Topic` | "papers on topic" / "topics of paper" |
| `:SUBFIELD_OF` | `Topic → Topic` | topic tree both ways |

**Org hierarchy both directions from a single stored edge** (your exact use case):
```cypher
// UPWARD: "they work at this dept → which belongs to which university?"
MATCH (p:Person {id:$id})-[:AFFILIATED_WITH]->(unit:Organization)
MATCH (unit)-[:PART_OF*0..]->(parent:Organization)
RETURN unit, collect(parent) AS hierarchy   // dept, faculty, university

// DOWNWARD: "what is below me?" / find experts in my sub-units
MATCH (org:Organization {id:$id})<-[:PART_OF*1..]-(sub:Organization)
RETURN sub
```
Same single `PART_OF` edge serves both — no second edge stored.

**`:CO_AUTHORED` is a real edge (your decision):** materialized once per
co-authoring pair with a `count` weight, stored in one direction, queried
**undirected** so both people see each other. Yes it's a lot of edges (co-author
graph), but one undirected hop replaces today's `person → DOI → person`
2-hop-with-aggregation in `ranked_person_collaborators.cypher`. It is *derived*,
so it's recomputed on each offline rebuild — never hand-maintained.

---

## 4. How every real query gets simpler & faster

Grounded in the actual `.cypher` files in `repositories/cypher/`.

**Autocomplete** (`autocomplete_search.cypher`, **106 lines** today — most of it
stripping `#uuid`, ranking `FULL_NAME` vs `FULL_NAME_ASCII`, resolving to
person-root):
```cypher
// proposed — name is canonical, full-text index does the work
CALL db.index.fulltext.queryNodes('person_name', $q) YIELD node, score
RETURN node.id AS id, node.name AS displayName, 'person' AS type
ORDER BY score DESC LIMIT $limit
```

**A person's publications / HyDE scope** (`person_similar_publications.cypher`):
```cypher
// today: resolve start → person-root → all LINKS_TO neighbours → filter
// proposed:
MATCH (p:Person {id:$id})-[:AUTHORED]->(pub:Publication)
WITH collect(pub) AS scope
CALL db.index.vector.queryNodes('output_embedding',$k,$emb) YIELD node,score
WHERE node IN scope
RETURN node.doi, node.title, node.year, node.abstract, score ORDER BY score DESC
```

**Top collaborators** (`ranked_person_collaborators.cypher`, today a 2-hop
`person-root → DOI → person-root` + the FULL_NAME ranking block):
```cypher
MATCH (p:Person {id:$id})-[c:CO_AUTHORED]-(other:Person)
RETURN other.id, other.name, c.n_outputs ORDER BY c.n_outputs DESC LIMIT $limit
```

**Find an expert by topic** (`org_topic_expert_edges.cypher` — your "find an
expert" case), now a clean typed path, optionally scoped to a sub-unit via
`PART_OF`:
```cypher
MATCH (t:Topic {name:$topic})<-[h:HAS_TOPIC]-(o:ResearchOutput)<-[:AUTHORED]-(p:Person)
WHERE p.is_uu_staff
RETURN p.id, p.name, count(o) AS works, avg(h.score) AS rel
ORDER BY works DESC LIMIT $limit
```

**Authors of a paper** (`publication_authors_by_doi.cypher`): no more `#uuid`
split / formatScore — `MATCH (:Publication {doi:$doi})<-[:AUTHORED]-(p:Person) RETURN p.name`.

---

## 5. Identity & merge (truthfulness)

- **Person merge ladder (no manual review):**
  `ORCID-exact` **OR** any shared strong ID match → **merge**;
  a strong ID (ORCID/Scopus) present on both but **conflicting** → **veto** (never merge);
  else fuzzy: **surname-exact + first-initial + ≥2 shared DOIs** (+ shared ROR affiliation).
  Low-certainty stays separate. Measured precision ≈ **99.5%** against the ORCID oracle.
- **ORCID is enrichment, not a node** — each of 194,748 ORCID records attaches to one
  Person and adds external ids (76,357 carry Scopus → strengthens the veto),
  employment, works, other-names.
- **Publication dedup by normalized DOI** (61,809 Pure∩OA collapse to one). No-DOI
  outputs (~191k Pure) keyed by `title+year+first-author` or kept separate.
- **Organization canonicalised by ROR** (not name — "Universiteit Utrecht" vs
  "Utrecht University" only join via `04pp8hn57`). Internal UU units have no ROR →
  Pure-only nodes under the UU root.
- **Yoda / RSD = add + light dedup:** Yoda 739 datasets (628 new DOIs, 839/841
  creator ORCIDs already known → link cleanly); RSD 64 software (link by
  contributor + concept_doi).
- **Provenance everywhere:** `_sources` on every node and edge → any fact traceable,
  graph fully rebuildable from bronze.

---

## 6. Constraints & indexes

```cypher
CREATE CONSTRAINT person_id  IF NOT EXISTS FOR (p:Person)         REQUIRE p.id IS UNIQUE;
CREATE CONSTRAINT output_id  IF NOT EXISTS FOR (o:ResearchOutput) REQUIRE o.id IS UNIQUE;
CREATE CONSTRAINT org_id     IF NOT EXISTS FOR (o:Organization)   REQUIRE o.id IS UNIQUE;
CREATE CONSTRAINT topic_id   IF NOT EXISTS FOR (t:Topic)          REQUIRE t.openalex_topic_id IS UNIQUE;

CREATE INDEX person_orcid  IF NOT EXISTS FOR (p:Person)         ON (p.orcid);
CREATE INDEX person_scopus IF NOT EXISTS FOR (p:Person)         ON (p.scopus_id);
CREATE INDEX out_doi       IF NOT EXISTS FOR (o:ResearchOutput) ON (o.doi);
CREATE INDEX out_year      IF NOT EXISTS FOR (o:ResearchOutput) ON (o.year);
CREATE INDEX org_ror       IF NOT EXISTS FOR (o:Organization)   ON (o.ror);

CREATE VECTOR INDEX output_embedding IF NOT EXISTS
  FOR (o:ResearchOutput) ON (o.embedding)
  OPTIONS {indexConfig:{`vector.dimensions`:1024, `vector.similarity_function`:'COSINE'}};

CREATE FULLTEXT INDEX person_name IF NOT EXISTS FOR (p:Person)         ON EACH [p.name];
CREATE FULLTEXT INDEX org_name    IF NOT EXISTS FOR (o:Organization)   ON EACH [o.name];
CREATE FULLTEXT INDEX output_text IF NOT EXISTS FOR (o:ResearchOutput) ON EACH [o.title,o.abstract];
```

---

## 7. Data-quality facts carried forward (measured from bronze)
- **Abstract coverage ≈ 59%** of unique publications → `has_abstract` flag; ~41%
  not vector-retrievable until backfilled (Crossref / Semantic Scholar candidate).
  **This, not the schema, is the biggest lever on HyDE quality.**
- **65% of Pure outputs have no DOI** → the dedup-key gap; needs the title+year+author
  fallback or accept-separate.
- **Merged-person ORCID ≈ 51% overall**, but UU staff much lower natively (≈11%) —
  lifted mainly by the OpenAlex merge supplying ORCID.
- **OpenAlex topics cover 98.5%** of works → `:Topic` is reliable.
- Person merge precision ≈ **99.5%**; OpenAlex author self-fragmentation is small
  (~1,050 by ORCID).

---

## 7b. Expected graph size (estimated from bronze)

| Nodes | ~count | | Edges | ~count |
|---|---|---|---|---|
| `:Person` | ~386k (364k OA + ~22k unmerged Pure) | | `:AUTHORED` | ~2.0M |
| `:Publication` | ~221k DOI'd (+ up to ~183k no-DOI Pure if kept) | | `:CO_AUTHORED` | several M (largest set — "a lot", as expected) |
| `:Dataset` / `:Software` | 739 / 64 | | `:AFFILIATED_WITH` | ~1M |
| `:Organization` | ~29k (25.5k ROR + 3.8k UU units) | | `:HAS_TOPIC` | ~400k |
| `:Topic` | ~4.5k (OpenAlex) | | `:PART_OF` | ~27k |

**~0.8M nodes vs today's 2.8M, and edges that are almost all *meaningful*** (authorship,
collaboration, affiliation) instead of identity-node plumbing. Today's 15M edges are
~half redundant mirrors + millions of `LINKS_TO` to `FULL_NAME`/identifier nodes; those
are gone. Smaller, denser with signal, faster to traverse.

## 8. Build plan (offline, from bronze → Neo4j)
1. **Publications** — dedup by DOI across Pure+OA (+ Yoda/RSD), attach abstracts &
   topics, decide no-DOI handling → `:ResearchOutput` set.
2. **People** — run the merge ladder; enrich matched persons with ORCID records →
   `:Person` set with identifiers as properties.
3. **Organizations** — canonicalise by ROR; build `PART_OF` (Pure internal +
   external lineage) → `:Organization` set.
4. **Edges** — `:AUTHORED`, `:AFFILIATED_WITH` (with periods), `:HAS_TOPIC`, and
   materialize `:CO_AUTHORED {count}`.
5. **Embed** — (title + abstract + topics) → write `embedding` → build indexes.
6. **Validate** — node/edge counts, orphan rate, a diff of person clusters vs the
   old person-roots as a "not worse than before" oracle, then load.

All as a **dry-run first** (counts + sample subgraph + sample merged profiles)
before anything writes to Neo4j.

---

## 9. Open decisions (need your call)
1. `:Dataset`/`:Software` as their own labels (proposed) vs a `kind` property on `:Publication`.
2. `:CO_AUTHORED` materialized (proposed — fast, rebuilt offline) — confirm.
3. Model `:Venue`/journals (ISSN) or keep journal as a property.
4. Backfill abstracts for the 41% (Crossref/Semantic-Scholar) — yes/no/later.
5. Postgres+pgvector vs Neo4j spike for the HyDE path — worth one comparison since
   bronze lets us build both for free.
