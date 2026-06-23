# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Fetch ROR and ORCID enrichment payloads into the bronze raw store.

Replaces the legacy graph-based enrichers (``ror_enrich`` / ``orcid_enrich`` /
``orcid_dump_enrich``), which sourced their identifier lists from the old live
graph and wrote results back into it. In the bronze/silver architecture the
silver chain reads ROR (`api.ror.org`) and ORCID (`api.orcid.org` /
`pub.orcid.org`) payloads straight from bronze — this script's only job is to
make sure those payloads exist for every identifier the harvest discovered.

Identifier lists come from the silver **staging** parquet produced by
``silver/extract.py``, so run order on the build server is:

    python -m app.scripts.harvest_full              # refresh bronze
    python -m app.scripts.silver.extract            # staging parquet (fast)
    python -m app.scripts.fetch_enrichments         # this script
    python -m app.scripts.silver.run_all            # full rebuild incl. enrichments

Fetches go through the bronze HTTP cache, so identifiers fetched in an earlier
run are skipped instantly — a re-run only pulls what's new.

Flags:
    --dry-run        count what would be fetched, fetch nothing
    --skip-orcid     only ROR (ORCID's public API is slow; see ORCID_CONCURRENCY)
    --limit N        stop after N fetches per source (smoke testing)
"""

import argparse
import asyncio
import logging
import os
import sys

from .harvesters import raw_store
from .harvesters.config import (
    ORCID_ACCESS_TOKEN, ORCID_API_BASE, ORCID_CLIENT_ID, ORCID_CLIENT_SECRET,
    ORCID_CONCURRENCY, ORCID_PROGRESS_EVERY,
    setup_logging,
)
from .harvesters.fetcher import _get_with_retry, _session, orcid_limiter

log = logging.getLogger("harvest.enrich")

STAGING = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver") + "/staging"

ROR_API = "https://api.ror.org/v2/organizations"


def _staging_column(table: str, column: str) -> set[str]:
    """Distinct non-null values of one column from a staging parquet table."""
    import duckdb

    path = f"{STAGING}/{table}.parquet"
    if not os.path.exists(path):
        log.warning("staging table missing, skipping: %s", path)
        return set()
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT DISTINCT {column} FROM '{path}' WHERE {column} IS NOT NULL"
    ).fetchall()
    con.close()
    return {r[0] for r in rows if r[0]}


def collect_rors() -> set[str]:
    """Every ROR id referenced by harvested data (OpenAlex work institutions)."""
    return _staging_column("src_oa_author_inst", "ror")


def collect_orcids() -> set[str]:
    """Every ORCID referenced by harvested data (Pure persons + OpenAlex authors)."""
    return (_staging_column("src_pure_person", "orcid")
            | _staging_column("src_oa_authorship", "orcid"))


def fetch_rors(rors: set[str], *, limit: int | None) -> int:
    fetched = 0
    for i, ror in enumerate(sorted(rors)):
        if limit and fetched >= limit:
            break
        # The bronze cache key is (method, url); cached ids return instantly.
        if _get_with_retry(f"{ROR_API}/{ror}") is not None:
            fetched += 1
        if (i + 1) % 500 == 0:
            log.info("ROR: %d/%d processed", i + 1, len(rors))
    return fetched


def _orcids_in_bronze() -> set[str]:
    """ORCIDs already cached under EITHER host (api./pub.orcid.org).

    Bronze keys by full URL, so a run that switches ORCID_API_BASE (e.g. the
    member host walls us and we continue on the public one) must not refetch
    records the other host already delivered — extract.py reads both hosts.
    """
    import re
    import sqlite3
    db = os.path.join(os.environ.get("BRONZE_DIR", ""), "bronze.sqlite")
    if not os.path.isfile(db):
        return set()
    rx = re.compile(r"orcid\.org/v3\.0/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])/record")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return {m.group(1) for (u,) in con.execute(
            "SELECT url FROM http WHERE url LIKE '%orcid.org%'")
            if (m := rx.search(u))}
    finally:
        con.close()


def _mint_orcid_token() -> str | None:
    """Fresh access token via the client-credentials flow, like the proven
    June-2026 member-enrichment run did on every start. The member host
    (api.orcid.org) bulk-walls stale stored tokens with blanket 403s while a
    freshly minted one sails through — never reuse a stored token for bulk."""
    if not (ORCID_CLIENT_ID and ORCID_CLIENT_SECRET):
        return None
    try:
        r = _session.post(
            "https://orcid.org/oauth/token",
            headers={"Accept": "application/json"},
            data={"client_id": ORCID_CLIENT_ID,
                  "client_secret": ORCID_CLIENT_SECRET,
                  "grant_type": "client_credentials",
                  "scope": "/read-public"},
            timeout=15,
        )
        r.raise_for_status()
        tok = r.json().get("access_token")
        if tok:
            log.info("ORCID: minted fresh access token")
        return tok
    except Exception as exc:
        log.warning("ORCID: token mint failed (%s) — falling back to stored token", exc)
        return None


async def fetch_orcids(orcids: set[str], *, limit: int | None) -> int:
    headers = {"Accept": "application/json"}
    token = _mint_orcid_token() or ORCID_ACCESS_TOKEN
    if token:
        headers["Authorization"] = f"Bearer {token}"
    base = ORCID_API_BASE.rstrip("/")

    cached = _orcids_in_bronze()
    todo = sorted(orcids - cached)
    if cached:
        log.info("ORCID: %d of %d already in bronze (any host), %d to fetch",
                 len(cached & orcids), len(orcids), len(todo))
    if limit:
        todo = todo[:limit]
    sem = asyncio.Semaphore(ORCID_CONCURRENCY)
    done = {"n": 0}

    async def _one(orcid: str):
        async with sem:
            # The token bucket bounds the actual request rate; the semaphore
            # only bounds in-flight threads (ORCID 403s when the rate slips).
            await asyncio.to_thread(
                _get_with_retry, f"{base}/{orcid}/record", None, headers,
                orcid_limiter,
            )
            done["n"] += 1
            if done["n"] % ORCID_PROGRESS_EVERY == 0:
                log.info("ORCID: %d/%d fetched", done["n"], len(todo))

    await asyncio.gather(*(_one(o) for o in todo))
    return done["n"]


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-orcid", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    if not raw_store.enabled():
        log.error("BRONZE_DIR is not set — enrichment payloads land in bronze; "
                  "refusing to run without it.")
        sys.exit(2)

    limit = args.limit or None

    rors = collect_rors()
    orcids = set() if args.skip_orcid else collect_orcids()
    log.info("identifiers found in staging: %d RORs, %d ORCIDs", len(rors), len(orcids))
    if args.dry_run:
        return

    n_ror = fetch_rors(rors, limit=limit)
    log.info("ROR done: %d processed", n_ror)
    if orcids:
        n_orcid = asyncio.run(fetch_orcids(orcids, limit=limit))
        log.info("ORCID done: %d processed", n_orcid)
    log.info("enrichment fetch complete — re-run the silver chain to pick the "
             "payloads up (python -m app.scripts.silver.run_all)")


if __name__ == "__main__":
    main()
