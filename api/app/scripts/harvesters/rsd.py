# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
RSD (Research Software Directory) harvester.

Fetches software packages from RSD's PostgREST API and parses them
using the exact same field extraction as the upstream harvester's parse_rsd_software().

Field extraction replicates upstream exactly:
- Per contributor: ORCID, FULL_NAME, ORGANIZATION_NAME
- Per software: DOI (concept or version), TITLE, YEAR, CATEGORY, LICENSE, ACCESS, URL_OTHER
"""

import asyncio
import logging

import numpy
import pandas as pd

from .config import ORG_NAME, RSD_ORGANIZATION, RSD_URL, SOURCE_RSD
from .fetcher import fetch_rsd
from .sink import HarvestSink
from .progress import SourceProgress

log = logging.getLogger("harvest.rsd")

HARVEST_SOURCE = "RSD"

# Exact license mapping from the upstream harvester's the upstream RSD harvester
LICENSE_MAPPING = {
    "Apache-2.0": "Apache 2.0",
    "MIT": "MIT",
    "GPL-3.0": "GPL 3.0",
    "GPL-3.0-only": "GPL 3.0",
    "GPL-3.0-or-later": "GPL 3.0",
    "GPL-2.0": "GPL 2.0",
    "GPL-2.0-only": "GPL 2.0",
    "GPL-2.0-or-later": "GPL 2.0",
    "AGPL-3.0": "AGPL 3.0",
    "AGPL-3.0-only": "AGPL 3.0",
    "AGPL-3.0-or-later": "AGPL 3.0",
    "LGPL-2.1": "LGPL 2.1",
    "LGPL-2.1-only": "LGPL 2.1",
    "LGPL-2.1-or-later": "LGPL 2.1",
    "LGPL-3.0": "LGPL 3.0",
    "LGPL-3.0-only": "LGPL 3.0",
    "LGPL-3.0-or-later": "LGPL 3.0",
    "LGPL-3.0+": "LGPL 3.0",
    "BSD-3-Clause": "BSD 3-Clause",
    "BSD-2-Clause": "BSD 2-Clause",
    "EUPL-1.2": "EUPL 1.2",
    "CC-BY-4.0": "CC BY",
    "CC-BY-SA-4.0": "CC BY-SA",
    "CC0-1.0": "CC0",
    "Multiple": "multiple",
    "Open Access": "open access",
}

# Exact access mapping: closed_source bool -> access string
ACCESS_MAPPING = {
    "True": "closed",
    "False": "open",
}


async def harvest_rsd(writer: HarvestSink, progress: SourceProgress):
    """Harvest software from the Research Software Directory.

    Uses the exact same RSD API endpoint and field selection as upstream.
    """
    progress.set_phase("configuring")
    rsd_url = RSD_URL
    rsd_org = RSD_ORGANIZATION

    if not rsd_url or not rsd_org:
        log.warning("RSD not configured (RSD_URL/RSD_ORGANIZATION), skipping")
        progress.set_phase("skipped")
        return

    # Exact URL from upstream: api/v1/organisation with nested select
    # This returns one record with a 'software' array containing all packages
    rsd_fields = (
        "software(brand_name,slug,concept_doi,closed_source,"
        "release(mention(doi,doi_registration_date,publication_year)),"
        "contributor(family_names,given_names,orcid,affiliation),"
        "license_for_software(license))"
        "&software.release.mention.order=doi_registration_date.desc"
    )
    full_url = f"{rsd_url}/api/v1/organisation?slug=eq.{rsd_org}&select={rsd_fields}"

    progress.set_phase("fetching")
    log.info("Harvesting RSD for %s from %s", ORG_NAME, rsd_url)

    progress.inc_inflight()
    try:
        harvest_data = await asyncio.to_thread(fetch_rsd, full_url)
    except Exception:
        log.exception("RSD harvest failed")
        progress.add_error()
        progress.set_phase("error")
        return
    finally:
        progress.dec_inflight()

    if not harvest_data:
        log.info("RSD: no data returned")
        progress.set_phase("done (empty)")
        return

    # Surface the API-level count IMMEDIATELY: how many software packages
    # RSD says it has for this org. Parsed dataframe row count below is
    # different (one row per (software, contributor) pair) and was the
    # misleading number that showed "228" when there are actually only 64
    # software packages.
    n_packages = 0
    if isinstance(harvest_data, list) and harvest_data:
        first = harvest_data[0]
        if isinstance(first, dict):
            sw = first.get("software") or []
            n_packages = len(sw) if isinstance(sw, list) else 0
    log.info("RSD: %d software packages returned by API", n_packages)
    if n_packages > 0:
        progress.set_total(n_packages)

    progress.set_phase("parsing")
    try:
        parsed_df = _parse_rsd(harvest_data)
    except Exception:
        log.exception("RSD parse failed")
        progress.add_error()
        progress.set_phase("error")
        return

    if parsed_df is None or parsed_df.empty:
        log.info("RSD: no records after parsing")
        progress.set_phase("done (empty)")
        return

    n_rows = len(parsed_df)
    # fetched = packages (the user-meaningful count); df rows are an
    # internal parse expansion (avg ~3-4 contributors per package).
    progress.add_fetched(n_packages or n_rows)
    log.info("RSD: parsed %d software packages -> %d author-rows",
             n_packages, n_rows)

    progress.set_phase("inserting")
    try:
        pairs = await asyncio.to_thread(_to_pairs, parsed_df)
        await writer.add_many(pairs)
        progress.add_inserted(n_packages or n_rows)
    except Exception:
        log.exception("RSD insert failed")
        progress.add_error()
        progress.set_phase("error")
        return

    progress.set_phase("done")
    log.info("RSD harvest complete: %d software packages (%d author-rows)",
             n_packages, n_rows)


def _parse_rsd(harvest_data: list) -> pd.DataFrame | None:
    """Parse RSD data using the EXACT same logic as the upstream harvester's parse_rsd_software().

    The RSD API returns a list with one element (the org), which contains
    a 'software' array with all packages and their nested data.
    """
    if not harvest_data:
        return None

    # harvest_data is a list; first element contains the 'software' key
    org_data = harvest_data[0] if isinstance(harvest_data, list) else harvest_data
    software_list = org_data.get("software") if isinstance(org_data, dict) else None
    if not software_list:
        log.warning("RSD: no 'software' key in response")
        return None

    rsd_parse = pd.DataFrame()

    for software_package in software_list:
        package_name = software_package.get("brand_name") or ""
        if not package_name:
            continue

        slug = software_package.get("slug") or ""
        rsd_url = RSD_URL
        package_url = f"{rsd_url}/software/{slug}" if slug else ""

        # DOI: concept DOI preferred, then version DOI from releases
        package_doi = software_package.get("concept_doi") or ""
        if not package_doi:
            # Try getting version DOI from first release mention
            releases = software_package.get("release") or []
            for release in releases:
                mentions = release.get("mention") if isinstance(release, dict) else []
                if isinstance(mentions, list) and mentions:
                    package_doi = mentions[0].get("doi") or ""
                    if package_doi:
                        package_name = package_name + " (version DOI)"
                        break
                elif isinstance(mentions, dict):
                    package_doi = mentions.get("doi") or ""
                    if package_doi:
                        package_name = package_name + " (version DOI)"
                        break

        if not package_doi:
            continue

        # Publication year from most recent DOI
        pub_year = ""
        releases = software_package.get("release") or []
        for release in releases:
            mentions = release.get("mention") if isinstance(release, dict) else []
            if isinstance(mentions, list) and mentions:
                pub_year = str(mentions[0].get("publication_year") or "")
                break
            elif isinstance(mentions, dict):
                pub_year = str(mentions.get("publication_year") or "")
                break

        # License
        license_val = ""
        licenses = software_package.get("license_for_software") or []
        if licenses and isinstance(licenses, list):
            raw_license = licenses[0].get("license") or ""
            if raw_license:
                license_val = LICENSE_MAPPING.get(raw_license, raw_license)

        # Access (closed_source bool)
        closed_source = software_package.get("closed_source")
        access = ""
        if closed_source is not None:
            access = ACCESS_MAPPING.get(str(closed_source), "")

        # Normalize DOI
        package_doi = package_doi.lower().strip()

        # Contributors: flatten using pandas.json_normalize (matches upstream)
        contributors = software_package.get("contributor") or []
        if not contributors:
            continue

        contributor_df = pd.json_normalize(contributors)
        contributor_df.fillna(value=numpy.nan, inplace=True)

        # Build FULL_NAME (matches upstream: family_names + ', ' + given_names)
        if "family_names" in contributor_df.columns and "given_names" in contributor_df.columns:
            contributor_df["FULL_NAME"] = (
                contributor_df["family_names"].fillna("") + ", " +
                contributor_df["given_names"].fillna("")
            )
        else:
            contributor_df["FULL_NAME"] = ""

        # Insert extracted fields
        contributor_df.insert(0, "access", access)
        contributor_df.insert(0, "license", license_val)
        contributor_df.insert(0, "package_year", pub_year)
        contributor_df.insert(0, "package_name", package_name)
        contributor_df.insert(0, "package_url", package_url)
        contributor_df.insert(0, "package_doi", package_doi)

        rsd_parse = pd.concat([rsd_parse, contributor_df], ignore_index=True)

    if rsd_parse.empty:
        return None

    # Restructure: rename columns to match the upstream harvester's output
    rsd_parse.rename(columns={
        "package_doi": "DOI",
        "orcid": "ORCID",
        "affiliation": "ORGANIZATION_NAME",
        "package_name": "TITLE",
        "package_year": "YEAR",
        "license": "LICENSE",
        "access": "ACCESS",
        "package_url": "URL_OTHER",
    }, inplace=True)
    rsd_parse["CATEGORY"] = "software"

    # UPSTREAM-EXTENSION: build avatar URL from contributor.avatar_id.
    # RSD serves avatars at <rsd_url>/image/rpc/get_image?uid=<avatar_id>.
    if "avatar_id" in rsd_parse.columns:
        rsd_url = RSD_URL
        def _avatar(aid):
            if not aid or not isinstance(aid, str):
                return ""
            return f"{rsd_url}/image/rpc/get_image?uid={aid}"
        rsd_parse["AVATAR_URL"] = rsd_parse["avatar_id"].apply(_avatar)
    else:
        rsd_parse["AVATAR_URL"] = ""

    return rsd_parse


def _to_pairs(parsed_df) -> list:
    """Convert parsed RSD DataFrame to NodePairs for batch insert."""
    from .sink import persons_to_pairs, dois_to_pairs, entities_to_pairs

    df = parsed_df
    all_pairs = []

    # 1. Persons: ORCID <-> FULL_NAME
    person_cols = [c for c in ["ORCID", "FULL_NAME"] if c in df.columns
                   and df[c].notna().any() and (df[c] != "").any()]
    if len(person_cols) >= 2:
        person_df = df[person_cols].dropna(how="all").drop_duplicates()
        person_df = person_df[(person_df != "").any(axis=1)]
        if not person_df.empty:
            all_pairs.extend(persons_to_pairs(person_df, HARVEST_SOURCE))

    # 2. DOIs
    doi_cols = ["ORCID", "DOI", "TITLE", "YEAR", "CATEGORY", "LICENSE", "ACCESS", "URL_OTHER"]
    doi_cols = [c for c in doi_cols if c in df.columns]
    if "DOI" in doi_cols and "ORCID" in doi_cols:
        doi_df = df[doi_cols].dropna(subset=["DOI"]).drop_duplicates()
        doi_df = doi_df[doi_df["DOI"] != ""]
        if not doi_df.empty:
            all_pairs.extend(dois_to_pairs(doi_df, HARVEST_SOURCE))

    # 3. Organizations
    if "ORCID" in df.columns and "ORGANIZATION_NAME" in df.columns:
        org_df = df[["ORCID", "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        org_df = org_df[(org_df["ORCID"] != "") & (org_df["ORGANIZATION_NAME"] != "")]
        if not org_df.empty:
            all_pairs.extend(entities_to_pairs(org_df, HARVEST_SOURCE))

    return all_pairs
