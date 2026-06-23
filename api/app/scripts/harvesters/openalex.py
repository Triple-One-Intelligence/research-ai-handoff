# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
OpenAlex harvester.

Harvests research works and person identifiers from OpenAlex, extracts
abstracts inline, and hands the parsed rows to the sink.

Field extraction matches the legacy harvester's parse_openalex() exactly:
- Per author: OPENALEX_ID_PERS, ORCID, FULL_NAME (separate rows)
- Per institution: ROR, ORGANIZATION_NAME (separate rows)
- Per work-author: DOI, TITLE, YEAR, CATEGORY, LICENSE, ACCESS
"""

import asyncio
import logging
from pathlib import PurePath

import pandas as pd

from .config import (
    ENABLE_OPENALEX_TOPICS, MAX_RECORDS_PER_SOURCE, OPENALEX_MAILTO, ORG_NAME,
    ORG_ROR, SOURCE_OPENALEX, YEAR_FIRST, YEAR_LAST,
)
from .fetcher import fetch_openalex, openalex_get, openalex_limiter, FetchError
from .sink import HarvestSink
from .progress import SourceProgress

log = logging.getLogger("harvest.openalex")

HARVEST_SOURCE = "OpenAlex"
OPENALEX_CHUNKSIZE = 150

# Exact category mapping carried over from the legacy harvester.
# Values are the canonical upstream RESEARCHRESULT_CATEGORY_* strings.
CATEGORY_MAPPING = {
    "article": "journal article",
    "book": "book",
    "book-chapter": "book chapter",
    "database": "data set",
    "dataset": "data set",
    "dissertation": "PhD thesis",
    "editorial": "editorial",
    "erratum": "memorandum",
    "letter": "letter to the editor",
    "monograph": "book",
    "other": "other contribution",
    "paratext": "other contribution",
    "peer-review": "review",
    "posted-content": "preprint",
    "preprint": "preprint",
    "proceedings": "conference article",
    "proceedings-article": "conference article",
    "reference-entry": "entry for encyclopedia or dictionary",
    "report": "report",
    "retraction": "retraction",
    "review": "review",
    "supplementary-materials": "other contribution",
}

# License mapping from upstream (matches LICENSE_MAPPING_OPENALEX upstream)
LICENSE_MAPPING = {
    "cc-by": "CC BY",
    "cc-by-sa": "CC BY-SA",
    "cc-by-nc": "CC BY-NC",
    "cc-by-nc-sa": "CC BY-NC-SA",
    "cc-by-nd": "CC BY-ND",
    "cc-by-nc-nd": "CC BY-NC-ND",
    "other-oa": "open access",
    "public-domain": "open access",
}

# Access mapping from upstream
ACCESS_MAPPING = {
    "True": "open",
    "False": "closed",
}


def _reconstruct_abstract(inverted_index: dict) -> str:
    if not inverted_index:
        return ""
    word_positions = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_positions.append((pos, word))
    word_positions.sort()
    return " ".join(w for _, w in word_positions)


def _lookup_category(item: str) -> str:
    """Category lookup; falls back to 'other contribution' (matches upstream)."""
    return CATEGORY_MAPPING.get(item, "other contribution")


def _lookup_license(item: str) -> str:
    return LICENSE_MAPPING.get(item, "")


def _lookup_access(item: str) -> str:
    return ACCESS_MAPPING.get(item, "")


def _normalize_doi(doi: str) -> str:
    """Normalize DOI: strip URL prefix, lowercase."""
    if doi.startswith("https://doi.org/"):
        doi = doi[len("https://doi.org/"):]
    return doi.lower().strip()


async def harvest_openalex(
    writer: HarvestSink,
    progress: SourceProgress,
):
    """Wrapper that logs any exception immediately."""
    try:
        await _harvest_openalex_inner(writer, progress)
    except Exception:
        log.exception("OpenAlex harvest crashed")
        progress.add_error()
        progress.set_phase("error")
        raise


async def _harvest_openalex_inner(
    writer: HarvestSink,
    progress: SourceProgress,
):
    """Harvest works from OpenAlex, year by year in parallel."""
    progress.set_phase("configuring")

    openalex_url = "https://api.openalex.org"
    org_ror = ORG_ROR

    if not openalex_url:
        log.warning("OpenAlex not configured, skipping")
        progress.set_phase("skipped")
        return

    if not org_ror:
        log.warning("Organization ROR not set for %s, skipping OpenAlex", ORG_NAME)
        progress.set_phase("skipped")
        return

    # Lineage resolution cache: openalex inst id (Iddd...) -> (ror, name).
    # Shared across all years so we don't re-fetch UU's parent chain 130 times.
    lineage_cache: dict[str, tuple[str, str]] = {}

    years = list(range(int(YEAR_FIRST), int(YEAR_LAST) + 1))
    log.info("Harvesting OpenAlex for %s (ROR=%s), years %s-%s",
             ORG_NAME, org_ror, YEAR_FIRST, YEAR_LAST)

    headers = {"Accept": "application/json"}
    if OPENALEX_MAILTO:
        # OpenAlex "polite pool": a contact address in the User-Agent grants a
        # higher, more reliable rate limit. Without it we hit aggressive limits
        # and whole years failed to fetch. See https://docs.openalex.org/.
        headers["User-Agent"] = f"research-ai/1.0 (mailto:{OPENALEX_MAILTO})"
    else:
        log.warning("OPENALEX_MAILTO is not set — not in the OpenAlex polite "
                    "pool; expect aggressive rate limiting on large fetches.")

    # Concurrency kept modest so paginated recent-year fetches don't burst past
    # the rate limit. With the polite pool + backoff this is comfortably safe.
    sem = asyncio.Semaphore(3)

    # Pre-fetch the per-year totals so the progress bar has a stable
    # denominator. Without this, parallel years each call add_total() on
    # their first page and the bar steps from 100% -> 80% -> 60% as new
    # years come online.
    #
    # ONE request, not 131: OpenAlex's `group_by=publication_year` returns a
    # per-year bucket count for the whole institution in a single response.
    # The previous implementation fired one count probe per year, all
    # concurrently and with no rate-limit/retry — that burst was what tripped
    # the per-second 429 (and the resulting IP-level throttle), and on failure
    # it silently reported "pre-counted 0 records", disabling the coverage
    # guard. The grouped probe is rate-limited + retried via openalex_get.
    progress.set_phase("counting")

    def _count_all_years_sync() -> dict[int, int]:
        url = (
            f"{openalex_url}/works"
            f"?filter=institutions.ror:{org_ror}"
            f"&group_by=publication_year"
            f"&per_page=1"
        )
        data = openalex_get(url, headers=headers)
        out: dict[int, int] = {}
        if not data:
            log.warning("OpenAlex grouped count returned no data — coverage "
                        "guard will be disabled for this run")
            return out
        for g in (data.get("group_by") or []):
            try:
                out[int(g.get("key"))] = int(g.get("count") or 0)
            except (TypeError, ValueError):
                continue
        return out

    progress.inc_inflight()
    try:
        year_counts = await asyncio.to_thread(_count_all_years_sync)
    finally:
        progress.dec_inflight()

    counts = [year_counts.get(y, 0) for y in years]
    for y, c in zip(years, counts):
        if c:
            log.info("OpenAlex year %d count: %d", y, c)
    total_records = sum(counts)
    if total_records > 0:
        progress.set_total(total_records)
    log.info("OpenAlex: pre-counted %d records across %d years (1 grouped request)",
             total_records, len(years))

    progress.set_phase("fetching")

    def _make_page_cb():
        # Total was set above; this only adds fetched.
        def cb(new_count: int, _year_total: int):
            progress.add_fetched(new_count)
        return cb

    async def _fetch_year(year: int):
        async with sem:
            url = (
                f"{openalex_url}/works"
                f"?filter=institutions.ror:{org_ror}"
                f",publication_year:{year}"
                f"&select=doi,publication_year,title,type,authorships,"
                f"primary_location,open_access,abstract_inverted_index,"
                f"primary_topic"
            )
            progress.inc_inflight()
            try:
                # Year-level retry on top of the per-page retry in the fetcher:
                # if a whole year still fails after page retries (FetchError),
                # wait and retry the year a couple times before giving up, so a
                # transient rate-limit spike never silently drops the year.
                last_err: Exception | None = None
                for year_attempt in range(1, 4):
                    try:
                        return await asyncio.to_thread(
                            fetch_openalex, url, headers,
                            chunksize=OPENALEX_CHUNKSIZE,
                            max_records=MAX_RECORDS_PER_SOURCE,
                            on_page=_make_page_cb(),
                        )
                    except FetchError as e:
                        last_err = e
                        log.warning("OpenAlex year %d fetch attempt %d/3 failed: %s",
                                    year, year_attempt, e)
                        if year_attempt < 3:
                            await asyncio.sleep(30 * year_attempt)
                # Exhausted: re-raise so gather records a visible error for this
                # year (never a silent "no records").
                raise last_err if last_err else FetchError(f"year {year} failed")
            finally:
                progress.dec_inflight()

    tasks = [_fetch_year(y) for y in years]
    year_results = await asyncio.gather(*tasks, return_exceptions=True)

    progress.set_phase("inserting")
    inserted_records = 0
    total_abstracts = 0
    failed_years: list[int] = []

    for year, result in zip(years, year_results):
        log.info("OpenAlex year %d: starting", year)
        if isinstance(result, Exception):
            log.exception("OpenAlex year %d failed: %s", year, result)
            progress.add_error()
            failed_years.append(year)
            continue

        if not result:
            log.info("OpenAlex year %d: no records, skipping", year)
            continue

        log.info("OpenAlex year %d: parsing %d works", year, len(result))
        parsed_df, abstracts = await asyncio.to_thread(_parse_openalex, result)

        if parsed_df is None or parsed_df.empty:
            log.info("OpenAlex year %d: empty after parsing", year)
            continue

        # Resolve OpenAlex lineage IDs into (ROR, ORGANIZATION_NAME) pairs and
        # rewrite the stub rows that _parse_openalex left behind. Result: each
        # author gets an edge to every ancestor institution in their lineage,
        # not just the leaf. Cheap: one HTTP call per ~100 unique lineage IDs
        # per year, and we cache across years via the resolver's `seen` dict.
        try:
            parsed_df = await _resolve_lineage_orgs(
                parsed_df, openalex_url, headers, lineage_cache
            )
        except Exception:
            log.exception("OpenAlex year %d: lineage resolution failed (continuing)",
                          year)

        n_works = len(result)
        inserted_records += n_works
        log.info("OpenAlex year %d: %d works → %d df rows, %d abstracts",
                 year, n_works, len(parsed_df), len(abstracts))

        try:
            log.info("OpenAlex year %d: building NodePairs", year)
            pairs = await asyncio.to_thread(_to_pairs, parsed_df)
            log.info("OpenAlex year %d: %d pairs built, inserting", year, len(pairs))
            await writer.add_many(pairs)
            # Credit the year's records all at once. add_many spawns
            # concurrent flush tasks and returns immediately; writer.close()
            # at the end blocks until they're actually persisted. Crediting
            # via per-flush callback would (a) double-count alongside any
            # remainder fix, and (b) keep firing AFTER the source is marked
            # done, making the dashboard inserted counter creep upward.
            progress.add_inserted(n_works)
            log.info("OpenAlex year %d: insert done", year)
        except Exception:
            log.exception("OpenAlex year %d: insert failed", year)
            progress.add_error()

        if abstracts:
            # Abstracts are embedded offline by the silver chain (delta-only via
            # the bronze embed cache); here we only count what was parsed.
            total_abstracts += len(abstracts)

    progress.set_phase("done")
    log.info("OpenAlex complete: %d works, %d abstracts parsed",
             inserted_records, total_abstracts)

    # Completeness guard: the count probe told us how many works to expect. If
    # we inserted far fewer, something went wrong (rate-limit storm, API
    # outage) and the dataset is silently degraded — surface it loudly so it's
    # caught before it reaches the frontend, rather than weeks later.
    if failed_years:
        log.error("OpenAlex: %d year(s) FAILED to fetch after retries: %s",
                  len(failed_years), sorted(failed_years))
    if total_records > 0:
        coverage = 100.0 * inserted_records / total_records
        if coverage < 90.0:
            log.error("OpenAlex coverage LOW: %.1f%% (%d/%d works). Expected "
                      "~100%%. Recent publications are likely missing — "
                      "investigate before trusting this harvest.",
                      coverage, inserted_records, total_records)
        else:
            log.info("OpenAlex coverage: %.1f%% (%d/%d works)",
                     coverage, inserted_records, total_records)


def _parse_openalex(harvest_data: list) -> tuple:
    """Parse OpenAlex data using the EXACT same logic as the upstream harvester's parse_openalex().

    Creates multiple rows per author:
    - One row for OPENALEX_ID_PERS <-> ORCID
    - One row for OPENALEX_ID_PERS <-> FULL_NAME
    - One row per institution: OPENALEX_ID_PERS <-> ROR + ORGANIZATION_NAME
    - One row for the research result: OPENALEX_ID_PERS <-> DOI etc.

    Also extracts abstracts for embedding.
    """
    parse_chunk = []
    abstracts = []

    for work in harvest_data:
        # Required fields — skip if missing (matches upstream)
        doi = work.get("doi") or ""
        title = work.get("title") or ""
        category = work.get("type") or ""
        if not doi or not title or not category:
            continue

        doi = _normalize_doi(doi)
        category = _lookup_category(category)
        pub_year = str(work.get("publication_year") or "")

        # License from primary_location
        primary_loc = work.get("primary_location") or {}
        license_val = primary_loc.get("license") or ""
        if license_val:
            license_val = _lookup_license(license_val)

        # Access from primary_location.is_oa
        is_oa = primary_loc.get("is_oa")
        access = ""
        if is_oa is not None:
            access = _lookup_access(str(is_oa))

        # Extract abstract for embedding
        inv_idx = work.get("abstract_inverted_index")
        if inv_idx and doi:
            abstract = _reconstruct_abstract(inv_idx)
            if abstract:
                abstracts.append((doi, abstract))

        # OpenAlex primary topic → research area (expertise). One per author so
        # a person's RESEARCH_AREA set aggregates to their actual topic profile,
        # powering "who works on X" and the right-panel competence section. Also
        # capture the broader field for coarse-grained filtering. Gated: off by
        # default because it adds many person↔competence edges.
        topic_name = field_name = ""
        if ENABLE_OPENALEX_TOPICS:
            primary_topic = work.get("primary_topic") or {}
            topic_name = (primary_topic.get("display_name") or "").strip()
            field_name = ((primary_topic.get("field") or {}).get("display_name") or "").strip()

        # Process each author (exact upstream logic)
        for authorship in (work.get("authorships") or []):
            author = authorship.get("author") or {}
            openalex_path = author.get("id") or ""
            if not openalex_path:
                continue
            openalex_id = PurePath(openalex_path).name

            # ORCID link (separate row)
            orcid_path = author.get("orcid") or ""
            if orcid_path:
                parse_chunk.append({
                    "OPENALEX_ID_PERS": openalex_id,
                    "ORCID": PurePath(orcid_path).name,
                })

            # Display name link (separate row)
            display_name = author.get("display_name") or ""
            if display_name:
                parse_chunk.append({
                    "OPENALEX_ID_PERS": openalex_id,
                    "FULL_NAME": display_name,
                })

            # Institutions (separate row per institution).
            # Also collect the OpenAlex `lineage` chain so the org hierarchy
            # (e.g. UMC Utrecht -> Utrecht University) is represented in the
            # graph, not just the leaf institution. Lineage entries are
            # OpenAlex internal IDs; the harvester resolves them in a single
            # batch call AFTER the year's works are parsed (see _resolve_lineage_orgs).
            for institution in (authorship.get("institutions") or []):
                ror_path = institution.get("ror") or ""
                if not ror_path:
                    continue
                row = {"OPENALEX_ID_PERS": openalex_id,
                       "ROR": PurePath(ror_path).name}
                inst_name = institution.get("display_name") or ""
                if inst_name:
                    row["ORGANIZATION_NAME"] = inst_name
                parse_chunk.append(row)

                # Stash lineage IDs for later batch resolution. We attach them
                # to the author so we can re-emit author->ancestor rows once
                # we've turned the IDs into (ROR, name) pairs.
                lineage_ids = institution.get("lineage") or []
                for lid in lineage_ids:
                    if not lid:
                        continue
                    lid_short = PurePath(lid).name
                    parse_chunk.append({
                        "OPENALEX_ID_PERS": openalex_id,
                        "_lineage_id": lid_short,
                    })

            # Research area (expertise) rows from the work's primary topic.
            if topic_name:
                parse_chunk.append({
                    "OPENALEX_ID_PERS": openalex_id,
                    "RESEARCH_AREA": topic_name,
                })
            if field_name and field_name != topic_name:
                parse_chunk.append({
                    "OPENALEX_ID_PERS": openalex_id,
                    "RESEARCH_AREA": field_name,
                })

            # Research result (one row per author-work pair)
            parse_chunk.append({
                "OPENALEX_ID_PERS": openalex_id,
                "DOI": doi,
                "TITLE": title,
                "YEAR": pub_year,
                "LICENSE": license_val,
                "ACCESS": access,
                "CATEGORY": category,
            })

    if not parse_chunk:
        return None, abstracts

    return pd.DataFrame(parse_chunk), abstracts


async def _resolve_lineage_orgs(
    parsed_df: pd.DataFrame,
    openalex_url: str,
    headers: dict,
    cache: dict,
) -> pd.DataFrame:
    """Resolve OpenAlex institution lineage IDs to (ROR, display_name) pairs.

    `_parse_openalex` leaves "stub" rows of the form
    {"OPENALEX_ID_PERS": <id>, "_lineage_id": "I123..."}. This helper:
      1) Collects all unique I-IDs not yet in `cache`.
      2) Bulk-fetches them via /institutions?filter=openalex:I1|I2|... (100/page).
      3) Adds resolved (author, ROR, ORGANIZATION_NAME) rows to the DataFrame.
      4) Drops the stub rows.

    Cache is shared across years to avoid re-fetching UU's parent chain
    once per harvest year.
    """
    if "_lineage_id" not in parsed_df.columns:
        return parsed_df

    stubs = parsed_df.dropna(subset=["_lineage_id"])
    stubs = stubs[stubs["_lineage_id"] != ""]
    if stubs.empty:
        return parsed_df.drop(columns=["_lineage_id"], errors="ignore")

    unique_ids = set(stubs["_lineage_id"].unique()) - set(cache.keys())
    if unique_ids:
        import httpx

        async def _resolve_chunk(chunk_ids: list[str]):
            url = (
                f"{openalex_url}/institutions"
                f"?filter=openalex:{('|').join(chunk_ids)}"
                f"&per_page=200"
                f"&select=id,ror,display_name"
            )
            try:
                # Share the global OpenAlex rate budget so lineage lookups
                # never burst alongside concurrent year fetches.
                await asyncio.to_thread(openalex_limiter.acquire)
                async with httpx.AsyncClient(headers=headers, timeout=30.0) as client:
                    r = await client.get(url)
                    r.raise_for_status()
                    data = r.json() or {}
            except Exception as e:
                log.warning("OpenAlex lineage resolve failed for %d IDs: %s",
                            len(chunk_ids), e)
                return
            for inst in data.get("results", []):
                iid = PurePath(inst.get("id") or "").name
                ror_path = inst.get("ror") or ""
                ror_short = PurePath(ror_path).name if ror_path else ""
                name = inst.get("display_name") or ""
                if iid:
                    cache[iid] = (ror_short, name)

        ids_list = sorted(unique_ids)
        # OpenAlex filter syntax tops out around 100 IDs per query.
        chunks = [ids_list[i:i + 100] for i in range(0, len(ids_list), 100)]
        await asyncio.gather(*(_resolve_chunk(c) for c in chunks))
        log.info("OpenAlex: resolved %d new lineage institutions "
                 "(cache size now %d)", len(unique_ids), len(cache))

    # Build resolved rows from stubs + cache, drop the stubs from the df.
    extra_rows = []
    for rec in stubs.to_dict("records"):
        lid = rec.get("_lineage_id")
        if not lid:
            continue
        info = cache.get(lid)
        if not info:
            continue
        ror, name = info
        if not ror and not name:
            continue
        row = {"OPENALEX_ID_PERS": rec.get("OPENALEX_ID_PERS") or ""}
        if ror:
            row["ROR"] = ror
        if name:
            row["ORGANIZATION_NAME"] = name
        extra_rows.append(row)

    df = parsed_df.drop(columns=["_lineage_id"], errors="ignore")
    if extra_rows:
        df = pd.concat([df, pd.DataFrame(extra_rows)], ignore_index=True)
    return df


def _to_pairs(parsed_df) -> list:
    """Convert parsed OpenAlex DataFrame to NodePairs for batch insert."""
    from .sink import persons_to_pairs, dois_to_pairs, entities_to_pairs, rors_to_pairs

    df = parsed_df
    all_pairs = []

    # 1. Person identity pairs
    person_cols = [c for c in ["OPENALEX_ID_PERS", "ORCID", "FULL_NAME"]
                   if c in df.columns and df[c].notna().any() and (df[c] != "").any()]
    if len(person_cols) >= 2:
        person_df = df[person_cols].dropna(how="all").drop_duplicates()
        person_df = person_df[(person_df != "").any(axis=1)]
        if not person_df.empty:
            all_pairs.extend(persons_to_pairs(person_df, HARVEST_SOURCE))

    # 2. ROR → organization name
    if "ROR" in df.columns and "ORGANIZATION_NAME" in df.columns:
        ror_df = df[["ROR", "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        ror_df = ror_df[(ror_df["ROR"] != "") & (ror_df["ORGANIZATION_NAME"] != "")]
        if not ror_df.empty:
            all_pairs.extend(rors_to_pairs(ror_df, HARVEST_SOURCE))

    # 3. Person → organization
    id_col = "OPENALEX_ID_PERS"
    if id_col in df.columns and "ORGANIZATION_NAME" in df.columns:
        org_df = df[[id_col, "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        org_df = org_df[(org_df[id_col] != "") & (org_df["ORGANIZATION_NAME"] != "")]
        if not org_df.empty:
            all_pairs.extend(entities_to_pairs(org_df, HARVEST_SOURCE))

    # 3b. Person → research area (competence)
    if id_col in df.columns and "RESEARCH_AREA" in df.columns:
        ra_df = df[[id_col, "RESEARCH_AREA"]].dropna(how="all").drop_duplicates()
        ra_df = ra_df[(ra_df[id_col] != "") & (ra_df["RESEARCH_AREA"] != "")]
        if not ra_df.empty:
            all_pairs.extend(entities_to_pairs(ra_df, HARVEST_SOURCE))

    # 4. Person → DOI
    doi_cols = [id_col, "DOI", "TITLE", "YEAR", "CATEGORY", "LICENSE", "ACCESS"]
    doi_cols = [c for c in doi_cols if c in df.columns]
    if "DOI" in doi_cols and id_col in doi_cols:
        doi_df = df[doi_cols].dropna(subset=["DOI"]).drop_duplicates()
        doi_df = doi_df[doi_df["DOI"] != ""]
        if not doi_df.empty:
            all_pairs.extend(dois_to_pairs(doi_df, HARVEST_SOURCE))

    return all_pairs
