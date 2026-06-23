<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Harvest Pipeline

The harvest collects research data from all upstream sources into the **bronze
raw store** (an SQLite file of zstd-compressed raw API payloads — see
`docs/bronze-layer-spec.md`). It does **not** write to any database: the typed
Neo4j graph is rebuilt offline from bronze by the silver chain and loaded as a
fresh import. This makes harvests repeatable, incremental and side-effect-free.

```
harvest (this doc)      silver chain                       deploy
bronze.sqlite   ──►     staging → gold → embeddings  ──►   neo4j-admin import
(raw payloads)          → neo4j CSVs                       (staging DB → dump → prod)
```

## Quick start (build server)

```bash
make harvest                 # all sources → bronze (incremental via HTTP cache)
make harvest-demo            # RSD + Yoda only (fast smoke test)
make harvest-log             # tail the live log of a running harvest

# After a harvest, rebuild the graph:
cd api && PYTHONPATH=. python3 -m app.scripts.silver.extract   # staging parquet
make fetch-enrichments       # pull ROR/ORCID payloads for new identifiers
cd api && PYTHONPATH=. python3 -m app.scripts.silver.run_all   # full rebuild
sudo bash scripts/import_neo4j_staging.sh                      # staging Neo4j
```

`BRONZE_REFRESH=1` (or `make harvest REFRESH=1`) forces fresh fetches of
already-cached URLs; otherwise a re-run only fetches what bronze doesn't have.

## Bronze / silver / gold — what the layer names mean

The pipeline follows the common "medallion" data-engineering pattern: data
flows through three quality tiers, and each tier can always be rebuilt from
the one below it.

| Layer | What it holds | Where |
|---|---|---|
| **Bronze** | Raw API responses, byte-for-byte as the source sent them (plus computed embeddings, cached by content hash). Never edited, only appended — it is the replayable source of truth, so parser bugs can be fixed and the graph rebuilt **without re-harvesting**. | `bronze.sqlite` (`BRONZE_DIR`) |
| **Silver** | Cleaned and normalised intermediate tables: one row per source record, parsed out of bronze with strict extractors, then deduplicated/clustered (person identities, org roots). | `$SILVER_DIR/staging/*.parquet` |
| **Gold** | The consumer-ready model: final node/edge tables plus embeddings, in the exact shape the application needs. Exported as `neo4j-admin import` CSVs. | `$SILVER_DIR/gold/*.parquet` → CSVs |

So: *bronze = what the sources said, silver = what we understood,
gold = what the app uses.* The Neo4j database itself is just a loaded copy of
gold — it is disposable and never the source of truth.

## Architecture

```
harvest_full.py          Orchestrator — runs all harvesters in parallel
fetch_enrichments.py     ROR + ORCID payload fetcher (bronze-driven, post-extract)
  harvesters/
    config.py            Env-based config + logging setup
    pure.py              Pure REST API harvester (research outputs, datasets, press, persons)
    openalex.py          OpenAlex harvester (works by institution ROR)
    rsd.py               Research Software Directory harvester
    yoda.py              Yoda/DataCite OAI-PMH harvester
    uustaff.py           UU Staff Pages harvester
    fetcher.py           Shared HTTP fetching (retries, rate limits, bronze capture)
    raw_store.py         Bronze raw store: transparent HTTP + embedding cache
    sink.py              Pair-counting sink (parse validation + progress totals)
    progress.py          Live terminal dashboard (ANSI cursor, per-source stats)
```

Every harvester fetches through `fetcher.py`, which transparently caches each
response in bronze — that capture **is** the harvest. The harvesters still
parse payloads into node-pair rows; the `sink` tallies them for the progress
dashboard and as a parse sanity check, then discards them (the silver chain
re-parses bronze with its own, stricter extractors).

## Sources

| Source    | What it fetches |
|-----------|-----------------|
| **Pure**  | Research outputs (articles, datasets, press/media), persons, org hierarchy |
| **OpenAlex** | Works by institution ROR with per-work authors/affiliations/topics |
| **RSD**   | Research software entries |
| **Yoda**  | Datasets via DataCite OAI-PMH |
| **UUstaff** | Staff page profiles (skipped when `UUSTAFF_URL` is empty) |
| **ROR** (`fetch_enrichments`) | Organisation records for every ROR id seen in the data |
| **ORCID** (`fetch_enrichments`) | Person records for every ORCID seen in the data |

`fetch_enrichments` reads its identifier lists from the silver *staging*
parquet, so run `silver.extract` first. ORCID's public API is slow
(`ORCID_CONCURRENCY` controls parallelism); a member API key
(`ORCID_API_BASE=https://api.orcid.org/v3.0` + `ORCID_ACCESS_TOKEN`) is much
faster. Both hosts' payloads are accepted by the silver extractor.

## Configuration

All config comes from environment variables (set in
`kube/research-ai-prod.env`):

| Variable | Purpose |
|----------|---------|
| `BRONZE_DIR` | Bronze raw store directory (required — the harvest refuses to run without it) |
| `BRONZE_REFRESH` | `1` to force fresh fetches of cached URLs |
| `PURE_URL` / `PURE_API_KEY` | Pure REST API |
| `HARVEST_ORG_ROR` | Home institution ROR (drives the OpenAlex works filter) |
| `HARVEST_YEAR_FIRST` / `HARVEST_YEAR_LAST` | Publication-year range for Pure/OpenAlex |
| `UUSTAFF_URL` | UU staff pages base URL (empty = skip) |
| `YODA_URL` / `YODA_SET` | DataCite OAI endpoint + set |
| `RSD_URL` / `RSD_ORGANIZATION` | Research Software Directory |
| `OPENALEX_MAILTO` | Polite-pool email for OpenAlex |
| `ORCID_API_BASE` | ORCID API base (default `https://pub.orcid.org/v3.0`) |
| `ORCID_ACCESS_TOKEN` | Optional bearer token (member API) |
| `ORCID_CONCURRENCY` | In-flight ORCID requests (default 24) |
| `SILVER_DIR` | Silver working dir (staging/gold/CSVs; used by `fetch_enrichments`) |

## From bronze to a running database

See `docs/install-new-server.md` for the full deployment path. In short: the
silver chain (`app/scripts/silver/run_all.py`) extracts bronze into staging
parquet, clusters person identities, builds gold tables, embeds outputs
(delta-only via the bronze embed cache), and exports `neo4j-admin import`
CSVs; `scripts/import_neo4j_staging.sh` loads them into the staging Neo4j,
which is then dumped and shipped to production.

## History

This pipeline originally wrote a single-label generic graph directly into
the live Neo4j during harvest, followed by ~16 in-place post-processing
steps (dedup, person-roots, org consolidation, enrichment). That write path
was removed when the typed graph + offline silver rebuild replaced the
legacy schema — see the git history of this file and
`harvesters/graph_writer.py` (deleted) if you need to dig it up.
