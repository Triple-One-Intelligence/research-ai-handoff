<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Bronze layer — implementation spec

Implements the raw-capture layer from `archived/data-pipeline-redesign.md`. Two
independent parts:

- **(A) A transparent cache** so a response/embedding is fetched/computed once
  and reused on every later rebuild — source-agnostic, captures verbatim.
- **(B) Widened field selection per source** so the cached responses are
  actually rich enough to re-decide what to use later.

Both matter: (A) without (B) just faithfully caches a thin response.

---

## A. The cache

### A1. HTTP response cache (Pure / OpenAlex / RSD / ORCID / ROR)

Cache at **HTTP-request granularity** — the most faithful, source-agnostic
point. Every paginated page is its own entry.

- **Key:** `sha256(method + "\n" + url + "\n" + canonical(query_params) + "\n" + sha256(body))`.
  Canonicalise params by sorting; this makes the key deterministic.
- **Store:** one SQLite file (e.g. `/work/bronze/http.sqlite`):
  ```
  http(key TEXT PRIMARY KEY, source TEXT, method TEXT, url TEXT,
       params_json TEXT, body_sha TEXT, status INT, fetched_at TEXT,
       headers_json TEXT, payload BLOB)        -- payload zstd-compressed
  ```
- **Integration:** wrap the low-level calls in `harvesters/fetcher.py`
  (`_get_with_retry` / `_post_with_retry`), which `fetch_enrichments.py`
  also reuses for ROR/ORCID. On `get(key)` hit → return stored
  payload, no network. On miss → fetch, store, return. **Only 2xx + 404 are
  cached** (404 = "no record" is a real, reusable answer); transient
  5xx/timeouts are not cached so they retry next run.
- **ROR / ORCID are deterministic** the same way: their id set is fixed by what
  Pure/OpenAlex/Yoda surface, so each record is fetched once and reused forever.
  (ROR also publishes a full CC0 Zenodo dump if we ever want the API out of the
  loop entirely — but at ~25k referenced orgs, cache-the-API is simpler.)
- **`--refresh`** flag (+ `BRONZE_REFRESH` env) bypasses reads, still writes —
  forces a fresh snapshot. Default TTL **infinite** (day-old data is fine).
- **ORCID timeout:** the ORCID client must pass an explicit total timeout
  (the missing one is what hung the last run). Cache-first means a re-run never
  re-hits ORCID at all.

### A2. Embedding cache

- **Key:** `sha256(model + "\n" + normalized_text)`.
- **Store:** SQLite or Parquet (`/work/bronze/embeddings.sqlite`):
  ```
  embed(key TEXT PRIMARY KEY, model TEXT, dim INT, vec BLOB, created_at TEXT)
  ```
  `vec` = raw float32 bytes (190k × 1024 f32 ≈ 0.8 GB — trivial).
- **Integration:** in `embedder._process_batch`, split the batch into
  **cache hits** (loaded from store) and **misses**; send only misses to
  Ollama; write new vectors back. A rebuild with the same abstracts → **zero
  GPU**.

### A3. Browsability ("easily go through it")

- Silver export: one Parquet per source (the normalised dataframes we already
  build), written next to bronze.
- A CLI is available: `python -m app.scripts.bronze stats` prints row counts and
  database size. The `get` and `export` sub-commands are planned but not yet
  implemented.
- Point **DuckDB** at the SQLite/Parquet for ad-hoc SQL exploration without touching
  Neo4j.

---

## B. Widen field selection (capture what we'll reasonably use)

Current selections are tuned to today's graph and drop reusable data. Add the
following. Pure field names are **Pure-API-version-specific** — gate each new
block fail-soft and validate with a `--probe` request before trusting it.

### B1. OpenAlex — `openalex.py` `select=` (currently:
`doi, publication_year, title, type, authorships, primary_location, open_access, abstract_inverted_index, primary_topic`)

Add: `cited_by_count`, `referenced_works`, `topics` (full list, not just
primary), `keywords`, `ids` (mag/pmid/pmcid), `language`, `biblio`
(volume/issue/pages), `grants` (funding), `sustainable_development_goals`,
`is_retracted`, `best_oa_location`, `counts_by_year`. (`cited_by_count` +
`referenced_works` are the long-requested citation data — A10 doc §4a.)

### B2. Pure persons — `PURE_PERSONS_FIELDS` (currently:
`uuid, name.*, orcid, visibility, ids, staffOrganisationAssociations(period+orgUuid), profilePhotos`)

Add: `keywordGroups.*` (expertise/skills), `descriptions.*` (profile bio →
profile embeddings), `links.*` / `webAddresses.*` (researcher URLs),
`disciplineAssociations.*` (research disciplines), `titles.*`,
`nameVariants.*` (dedup), `educations.*`, `professionalQualifications.*`,
`email`/`contactInformation` if exposed.

### B3. Pure research outputs — `PURE_RESOUTS_FIELDS_BASE` (currently:
`uuid, title, type, openAccess, visibility, workflow, publicationStatuses, personAssociations, electronicVersions(doi/access/license)`)

Add: **`abstract.*`** (Pure abstracts → more embedding coverage, less reliance
on OpenAlex), `keywordGroups.*`, `language.*`, `journalAssociation.*`
(journal/ISSN), bibliographic detail (pages/volume/issue), `publisher.*`,
`organisationalUnits.*` (producing department), `totalNumberOfAuthors`,
`event.*` (conference), `relatedProjects`/`associatedProjects`, `links.*`.

### B4. Pure organisations — `PURE_ORGS_FIELDS` (currently:
`uuid, name.*, type.*, parents.*, period.endDate, visibility`)

Add: `ids.*` (**ROR + external org ids** — feeds org consolidation directly),
`nameVariants.*`, `address.*` (country), `webAddresses.*`.

### B5. RSD — `rsd.py` nested `select` (line ~83)

Widen to include: concept DOI, contributors with ORCID, keywords, programming
languages, licenses, repository URLs, related publications/mentions, releases.

---

## C. Candidate additional sources (deterministic, cacheable)

The cache is generic HTTP, so adding a source = "point a fetcher at it"; bronze
captures it automatically. Everything below is keyed deterministically (per DOI,
ORCID, ROR, or OpenAlex id) and is open/API-friendly. Ranked by ROI for the
frontend's job (accurate expert finding + RAG).

**High value:**
- **Crossref** (`api.crossref.org/works/{doi}`) — abstracts where Pure/OpenAlex
  lack them, references, funders, license, ISSN, author affiliations + ORCID.
  Biggest abstract-coverage + reference-graph win. Free, polite-pool with email.
- **OpenAlex Author + Institution objects** (`/authors/{id}`, `/institutions/{id}`)
  — we currently only pull works-by-institution. Author objects carry the full
  topic profile, counts_by_year, h-index, affiliation timeline — directly feeds
  ORCID-independent expert finding + profile embeddings.
- **Unpaywall** (`api.unpaywall.org/v2/{doi}`) — OA status + full-text PDF
  locations per DOI. The gateway to full-text retrieval.
- **Semantic Scholar Graph** (`api.semanticscholar.org`) — abstracts, TLDR
  summaries, influential-citation counts, citation contexts. Strong RAG signal.

**Medium value:**
- **Wikidata** (SPARQL by ORCID/ROR) — extra cross-source id links + aliases →
  more dedup bridges; researcher/org disambiguation.
- **DataCite REST** (beyond the Yoda OAI feed) — richer dataset metadata,
  related-identifier graph.
- **GitHub/GitLab** for RSD software outputs (we have GITHUB nodes) — languages,
  stars, README → richer software-entity text.

**Compute outputs worth persisting alongside embeddings:**
- **Reranker scores** keyed by `sha256(model+query+doc)` — makes retrieval-eval
  iteration free.
- **Any LLM-based extraction** we add later (topic/skill extraction,
  summaries) — expensive to recompute, deterministic enough at temp 0; cache it.

**Explicitly out:** Scopus / Web of Science (need paid keys), Google Scholar /
LinkedIn (scraping violates ToS). Scopus *author ids* are already in the graph
(72k) — usable as cross-refs, just not as a fetch source without a key.

## Sequencing

1. Build A1 (HTTP cache) + A2 (embed cache) behind the existing fetcher/embedder
   — zero behaviour change except cache-first + the ORCID timeout.
2. Apply B1–B5 field widening (fail-soft, probe Pure first).
3. One harvest → populates bronze fully (last time we pay full API + GPU).
4. A3 silver export + DuckDB browse.
5. From here, all graph/schema/dedup experiments rebuild from bronze for free.
