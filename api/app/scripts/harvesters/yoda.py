# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
Yoda (DataCite OAI-PMH) harvester.

Fetches dataset metadata from Yoda via DataCite's OAI-PMH endpoint using
Sickle, then parses the raw XML with xmltodict.

Field extraction matches the legacy harvester's parse_yoda_datacite() exactly:
- Per creator/contributor: FULL_NAME, ORCID, SCOPUS_AUTHOR_ID, ISNI,
  RESEARCHER_ID, DIGITAL_AUTHOR_ID, ORGANIZATION_NAME
- Per dataset: DOI, TITLE, YEAR, CATEGORY, LICENSE, ACCESS
"""

import asyncio
import logging
from io import StringIO

import pandas as pd

from .config import ORG_NAME, YODA_SET, YODA_URL
from .sink import HarvestSink
from .progress import SourceProgress

log = logging.getLogger("harvest.yoda")

HARVEST_SOURCE = "Yoda"

# Exact category mapping carried over from the legacy harvester.
# Values are canonical upstream RESEARCHRESULT_CATEGORY_* strings.
CATEGORY_MAPPING = {
    "Research Data": "data set",
    "Computer code": "software",
    "Model": "model",
    "Method Description": "method description",
    "Other Document": "other contribution",
}

# Exact license mapping from upstream (LICENSE_MAPPING_YODA).
# Yoda emits the URIs with a /4.0/legalcode suffix.
_YODA_LIC_PFX = "https://creativecommons.org/licenses/"
_YODA_LIC_SFX = "/4.0/legalcode"
LICENSE_MAPPING = {
    _YODA_LIC_PFX + "by"        + _YODA_LIC_SFX: "CC BY",
    _YODA_LIC_PFX + "by-nc"     + _YODA_LIC_SFX: "CC BY-NC",
    _YODA_LIC_PFX + "by-nc-nd"  + _YODA_LIC_SFX: "CC BY-NC-ND",
    _YODA_LIC_PFX + "by-nc-sa"  + _YODA_LIC_SFX: "CC BY-NC-SA",
    _YODA_LIC_PFX + "by-nd"     + _YODA_LIC_SFX: "CC BY-ND",
    _YODA_LIC_PFX + "by-sa"     + _YODA_LIC_SFX: "CC BY-SA",
    "https://opendatacommons.org/licenses/by/1.0/": "ODC-BY 1.0",
}

# Exact access mapping from upstream
ACCESS_MAPPING = {
    "info:eu-repo/semantics/openAccess": "open",
    "info:eu-repo/semantics/restrictedAccess": "restricted",
    "info:eu-repo/semantics/closedAccess": "closed",
    "http://purl.org/coar/access_right/c_abf2": "open",
    "http://purl.org/coar/access_right/c_f1cf": "restricted",
    "http://purl.org/coar/access_right/c_14cb": "closed",
}

# Name identifier scheme mapping
NAME_ID_SCHEMES = {
    "ORCID": "ORCID",
    "DAI": "DIGITAL_AUTHOR_ID",
    "Author identifier (Scopus)": "SCOPUS_AUTHOR_ID",
    "ResearcherID (Web of Science)": "RESEARCHER_ID",
    "ISNI": "ISNI",
}


async def harvest_yoda(writer: HarvestSink, progress: SourceProgress):
    """Harvest datasets from Yoda via DataCite OAI-PMH."""
    progress.set_phase("configuring")
    yoda_url = YODA_URL
    yoda_set = YODA_SET

    if not yoda_url or not yoda_set:
        log.warning("Yoda not configured (YODA_URL/YODA_SET), skipping")
        progress.set_phase("skipped")
        return

    log.info("Harvesting Yoda for %s (set=%s)", ORG_NAME, yoda_set)

    # Pre-fetch the OAI completeListSize so the dashboard has a stable
    # denominator from the first page. One extra HTTP request, but the user
    # otherwise sees "?? %" until pagination is done.
    progress.set_phase("counting")
    try:
        total_expected = await asyncio.to_thread(
            _count_yoda_total, yoda_url, yoda_set
        )
    except Exception:
        log.exception("Yoda: completeListSize probe failed (continuing)")
        total_expected = 0
    if total_expected > 0:
        progress.set_total(total_expected)
        log.info("Yoda: expecting %d records (completeListSize)", total_expected)
    else:
        log.info("Yoda: no upfront count available — will discover during fetch")

    progress.set_phase("fetching")

    progress.inc_inflight()
    try:
        raw_xml_records = await asyncio.to_thread(
            _fetch_yoda_raw, yoda_url, yoda_set, progress
        )
    except Exception:
        log.exception("Yoda harvest failed")
        progress.add_error()
        progress.set_phase("error")
        return
    finally:
        progress.dec_inflight()

    if not raw_xml_records:
        log.info("Yoda: no records fetched")
        progress.set_phase("done (empty)")
        return

    n_raw = len(raw_xml_records)
    log.info("Yoda: fetched %d raw XML records%s", n_raw,
             f" (of {total_expected} expected)" if total_expected else "")

    progress.set_phase("parsing")
    try:
        parsed_df = _parse_yoda(raw_xml_records)
    except Exception:
        log.exception("Yoda parse failed")
        progress.add_error()
        progress.set_phase("error")
        return

    if parsed_df is None or parsed_df.empty:
        log.info("Yoda: no records after parsing")
        progress.set_phase("done (empty)")
        return

    n = len(parsed_df)
    # Don't add_fetched(n) here — _fetch_yoda_raw already incremented fetched
    # once per raw XML record. parsed_df has one row per (dataset, creator)
    # so its row count is a different denominator (creators ≥ datasets).
    log.info("Yoda: parsed %d author-rows from %d datasets", n, n_raw)

    progress.set_phase("inserting")
    try:
        pairs = await asyncio.to_thread(_to_pairs, parsed_df)
        await writer.add_many(pairs)
        progress.add_inserted(n)
    except Exception:
        log.exception("Yoda insert failed")
        progress.add_error()
        progress.set_phase("error")
        return

    progress.set_phase("done")
    log.info("Yoda harvest complete: %d records", n)


def _count_yoda_total(yoda_url: str, yoda_set: str) -> int:
    """Probe DataCite OAI-PMH for completeListSize via a ListIdentifiers call.

    Returns 0 if the endpoint doesn't echo a completeListSize (some servers
    don't); the harvester then falls back to discovering the count via the
    full fetch loop.
    """
    import re
    import urllib.request
    import urllib.parse

    params = {
        "verb": "ListIdentifiers",
        "metadataPrefix": "oai_datacite",
        "set": yoda_set,
    }
    url = f"{yoda_url}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            body = resp.read(20000).decode("utf-8", errors="replace")
    except Exception:
        return 0
    m = re.search(r'completeListSize="(\d+)"', body)
    if not m:
        return 0
    try:
        return int(m.group(1))
    except ValueError:
        return 0


def _fetch_yoda_raw(yoda_url: str, yoda_set: str, progress=None) -> list[str]:
    """Fetch raw XML records from Yoda via Sickle.

    Routes through the bronze raw store (when BRONZE_DIR is set) so the raw OAI
    XML is captured for later offline rebuilds. Sickle manages its own HTTP, so
    we cache the whole record list as one entry keyed by (url, set) rather than
    per HTTP page.
    """
    from . import raw_store

    cache_url = f"{yoda_url}#oai_datacite/{yoda_set}"
    cached = raw_store.http_get("OAI", cache_url)
    if cached is not raw_store.MISS and cached is not None:
        if progress:
            progress.add_fetched(len(cached))
        return cached

    from sickle import Sickle

    sickle = Sickle(yoda_url)
    records = sickle.ListRecords(
        metadataPrefix="oai_datacite",
        ignore_deleted=True,
        set=yoda_set,
    )

    raw_records = []
    for record in records:
        raw_records.append(record.raw)
        if progress:
            progress.add_fetched(1)

    raw_store.http_put("OAI", cache_url, None, 200, raw_records)
    return raw_records


def _parse_yoda(raw_xml_records: list[str]) -> pd.DataFrame | None:
    """Parse Yoda DataCite XML using xmltodict.

    Replicates the upstream harvester's parse_yoda_datacite() exactly:
    1. Wrap XML in <makewellformedxml> tags
    2. Parse with xmltodict
    3. Extract creators and contributors via flatten_row()
    4. Restructure and process
    """
    import xmltodict

    # Wrap in well-formed XML (matches the upstream harvester's approach)
    xml_str = "<makewellformedxml>" + "".join(raw_xml_records) + "</makewellformedxml>"

    try:
        doc = xmltodict.parse(xml_str)
    except Exception:
        log.exception("Yoda: xmltodict parse failed")
        return None

    records = doc.get("makewellformedxml", {}).get("record")
    if records is None:
        log.warning("Yoda: no records in parsed XML")
        return None

    if isinstance(records, dict):
        records = [records]  # Single record case

    rowdict = []
    for item in records:
        try:
            metadata = item.get("metadata", {})
            oai_datacite = metadata.get("oai_datacite", {})
            resource = oai_datacite.get("payload", {}).get("resource", {})
            if not resource:
                continue

            # Process creators (matches upstream exactly)
            creators_container = resource.get("creators", {})
            if creators_container:
                creators = creators_container.get("creator")
                if creators:
                    if isinstance(creators, dict):
                        creators = [creators]
                    for creator in creators:
                        if isinstance(creator, str):
                            # Simple string name (no nested data)
                            newdict = _flatten_row(resource, {"contributorName": creator})
                            rowdict.append(newdict)
                        elif isinstance(creator, dict):
                            newdict = _flatten_row(resource, creator)
                            rowdict.append(newdict)

            # Process contributors (matches upstream exactly)
            contributors_container = resource.get("contributors", {})
            if contributors_container:
                contributors = contributors_container.get("contributor")
                if contributors:
                    if isinstance(contributors, dict):
                        contributors = [contributors]
                    for contributor in contributors:
                        if isinstance(contributor, str):
                            newdict = _flatten_row(resource, {"contributorName": contributor})
                            rowdict.append(newdict)
                        elif isinstance(contributor, dict):
                            newdict = _flatten_row(resource, contributor)
                            rowdict.append(newdict)

        except Exception:
            log.debug("Yoda: failed to parse one record", exc_info=True)

    if not rowdict:
        return None

    df = pd.DataFrame(rowdict)

    # Restructure: rename columns (matches the upstream harvester's restructure_parse)
    df.rename(columns={
        "contributorName": "FULL_NAME",
        "affiliation": "ORGANIZATION_NAME",
        "resourceType": "CATEGORY",
    }, inplace=True)

    # Ensure all expected columns exist
    for col in ["DOI", "CATEGORY", "FULL_NAME", "DIGITAL_AUTHOR_ID", "ORCID",
                "SCOPUS_AUTHOR_ID", "ISNI", "RESEARCHER_ID", "TITLE", "YEAR",
                "LICENSE", "ACCESS", "ORGANIZATION_NAME", "ROR"]:
        if col not in df.columns:
            df[col] = ""

    df = df[["DOI", "CATEGORY", "FULL_NAME", "DIGITAL_AUTHOR_ID", "ORCID",
             "SCOPUS_AUTHOR_ID", "ISNI", "RESEARCHER_ID", "TITLE", "YEAR",
             "LICENSE", "ACCESS", "ORGANIZATION_NAME", "ROR"]].copy()

    # Process: explode multi-valued ORGANIZATION_NAME + ROR in parallel so
    # each row ends up with exactly one (org, ror) pair. _flatten_row stores
    # them as aligned lists (one ROR slot per affiliation, '' when absent);
    # we normalize both to lists of the same length here, then do a single
    # pandas parallel-explode. Without this, list-valued ROR cells survive
    # into drop_duplicates() downstream and crash on "unhashable type: list".
    def _as_list(x):
        if isinstance(x, list):
            return x
        if isinstance(x, str):
            return [x]
        return [""]

    df["ORGANIZATION_NAME"] = df["ORGANIZATION_NAME"].apply(_as_list)
    df["ROR"] = df["ROR"].apply(_as_list)

    # Pad/truncate ROR to match ORGANIZATION_NAME length row-by-row so
    # parallel-explode stays aligned even if upstream ever mis-aligns them.
    def _align(row):
        orgs = row["ORGANIZATION_NAME"] or [""]
        rors = row["ROR"] or [""]
        if len(rors) < len(orgs):
            rors = rors + [""] * (len(orgs) - len(rors))
        elif len(rors) > len(orgs):
            rors = rors[:len(orgs)]
        return pd.Series({"ORGANIZATION_NAME": orgs, "ROR": rors})

    df[["ORGANIZATION_NAME", "ROR"]] = df.apply(_align, axis=1)
    df = df.explode(["ORGANIZATION_NAME", "ROR"]).reset_index(drop=True)
    df["ORGANIZATION_NAME"] = df["ORGANIZATION_NAME"].fillna("").astype(str)
    df["ROR"] = df["ROR"].fillna("").astype(str)

    # Map categories (matches the upstream harvester's RESEARCHRESULT_CATEGORY_MAPPING_YODA).
    # Strip whitespace, fall back to "other contribution" for unknown values.
    def _map_cat(x):
        if not x or not isinstance(x, str):
            return "other contribution"
        return CATEGORY_MAPPING.get(x.strip(), "other contribution")
    df["CATEGORY"] = df["CATEGORY"].apply(_map_cat)

    # Fill NaN with empty string
    df.fillna("", inplace=True)

    return df


def _flatten_row(resource: dict, name_dict: dict) -> dict:
    """Extract fields from a DataCite resource + name entry.

    Replicates the upstream harvester's flatten_row() logic exactly:
    - From resource: DOI, TITLE, YEAR, resourceType, rights (license/access)
    - From name_dict: contributorName, nameIdentifier(s), affiliation(s)
    """
    new_record = {}

    # Extract fields from the resource (shared across all names)
    # DOI
    identifier = resource.get("identifier", {})
    if isinstance(identifier, dict):
        if identifier.get("@identifierType") == "DOI":
            new_record["DOI"] = identifier.get("#text", "")
    elif isinstance(identifier, str):
        new_record["DOI"] = identifier

    # Title
    titles = resource.get("titles", {})
    title = titles.get("title", "") if isinstance(titles, dict) else ""
    if isinstance(title, dict):
        title = title.get("#text", "")
    elif isinstance(title, list):
        title = title[0] if title else ""
        if isinstance(title, dict):
            title = title.get("#text", "")
    new_record["TITLE"] = title

    # Publication year
    dates = resource.get("dates", {})
    if isinstance(dates, dict):
        date_list = dates.get("date", "")
        if isinstance(date_list, list) and date_list:
            date_val = date_list[0]
            if isinstance(date_val, dict):
                date_val = date_val.get("#text", "")
            new_record["YEAR"] = str(date_val)[:4] if date_val else ""
        elif isinstance(date_list, dict):
            date_val = date_list.get("#text", "")
            new_record["YEAR"] = str(date_val)[:4] if date_val else ""
        elif isinstance(date_list, str):
            new_record["YEAR"] = date_list[:4]
    pub_year = resource.get("publicationYear", "")
    if pub_year and not new_record.get("YEAR"):
        new_record["YEAR"] = str(pub_year)

    # Resource type
    res_type = resource.get("resourceType", {})
    if isinstance(res_type, dict):
        new_record["resourceType"] = res_type.get("#text", "")
    elif isinstance(res_type, str):
        new_record["resourceType"] = res_type

    # Rights (license + access)
    rights_list_container = resource.get("rightsList", {})
    if isinstance(rights_list_container, dict):
        rights_list = rights_list_container.get("rights", [])
        if isinstance(rights_list, dict):
            rights_list = [rights_list]
        if isinstance(rights_list, list):
            # First entry = access, second = license (matches upstream)
            if len(rights_list) >= 1:
                uri = rights_list[0].get("@rightsURI", "")
                new_record["ACCESS"] = ACCESS_MAPPING.get(uri, "")
            if len(rights_list) >= 2:
                uri = rights_list[1].get("@rightsURI", "")
                new_record["LICENSE"] = LICENSE_MAPPING.get(uri, "")

    # Extract fields from the name dict
    # contributorName / creatorName
    for name_key in ("contributorName", "creatorName"):
        val = name_dict.get(name_key)
        if val:
            if isinstance(val, dict):
                val = val.get("#text", "")
            new_record["contributorName"] = val

    # Name identifiers (ORCID, Scopus, DAI, etc.)
    name_ids = name_dict.get("nameIdentifier")
    if name_ids:
        if isinstance(name_ids, dict):
            name_ids = [name_ids]
        if isinstance(name_ids, list):
            for nid in name_ids:
                if isinstance(nid, dict):
                    scheme = nid.get("@nameIdentifierScheme", "")
                    value = nid.get("#text", "")
                    col_name = NAME_ID_SCHEMES.get(scheme)
                    if col_name and value:
                        new_record[col_name] = value

    # Affiliations
    # UPSTREAM-EXTENSION: Upstream has a TODO to extract the ROR from
    # `affiliationIdentifier` when `affiliationIdentifierScheme == 'ROR'`.
    # Do it here so Yoda's ORGANIZATION_NAME nodes get a sibling ROR node
    # and org consolidation can cluster them with OpenAlex/Pure orgs.
    affiliations = name_dict.get("affiliation")
    if affiliations:
        if isinstance(affiliations, str):
            new_record["affiliation"] = affiliations
        elif isinstance(affiliations, dict):
            new_record["affiliation"] = affiliations.get("#text", "")
            _ror = _extract_ror(affiliations)
            if _ror:
                new_record["ROR"] = _ror
        elif isinstance(affiliations, list):
            # Keep aff_list and ror_list parallel-aligned (one ROR slot per
            # affiliation, '' when absent). The DataFrame later
            # parallel-explodes both columns, so element-wise pairing must
            # hold. Mis-aligning them drops data.
            aff_list: list[str] = []
            ror_list: list[str] = []
            for aff in affiliations:
                if isinstance(aff, str):
                    aff_list.append(aff)
                    ror_list.append("")
                elif isinstance(aff, dict):
                    aff_list.append(aff.get("#text", ""))
                    ror_list.append(_extract_ror(aff) or "")
            if len(aff_list) > 1:
                new_record["affiliation"] = aff_list
                new_record["ROR"] = ror_list
            elif aff_list:
                new_record["affiliation"] = aff_list[0]
                new_record["ROR"] = ror_list[0]

    return new_record


def _extract_ror(aff: dict) -> str:
    """Extract a ROR identifier from a DataCite <affiliation> dict.

    DataCite emits:
        <affiliation affiliationIdentifier="https://ror.org/04pp8hn57"
                     affiliationIdentifierScheme="ROR">Utrecht University</affiliation>
    xmltodict turns those attributes into '@affiliationIdentifier' and
    '@affiliationIdentifierScheme'. Returns the bare ROR (last path segment)
    or '' if not present.
    """
    scheme = (aff.get("@affiliationIdentifierScheme") or "").upper()
    if scheme != "ROR":
        return ""
    ident = aff.get("@affiliationIdentifier") or ""
    if not ident:
        return ""
    # Strip URL prefix; ROR shortcode is the last path segment.
    return ident.rstrip("/").rsplit("/", 1)[-1]


def _to_pairs(parsed_df) -> list:
    """Convert parsed Yoda DataFrame to NodePairs for batch insert."""
    from .sink import persons_to_pairs, dois_to_pairs, entities_to_pairs, rors_to_pairs

    df = parsed_df
    all_pairs = []

    person_id_cols = [c for c in ["ORCID", "FULL_NAME", "SCOPUS_AUTHOR_ID",
                                   "ISNI", "RESEARCHER_ID", "DIGITAL_AUTHOR_ID"]
                      if c in df.columns and df[c].notna().any() and (df[c] != "").any()]

    # 1. Person identity pairs
    if len(person_id_cols) >= 2:
        person_df = df[person_id_cols].dropna(how="all").drop_duplicates()
        person_df = person_df[(person_df != "").any(axis=1)]
        if not person_df.empty:
            all_pairs.extend(persons_to_pairs(person_df, HARVEST_SOURCE))

    # 2. For each person identifier: DOI + org connections
    doi_base_cols = ["DOI", "TITLE", "YEAR", "CATEGORY", "LICENSE", "ACCESS"]
    doi_base_present = [c for c in doi_base_cols if c in df.columns]

    for id_col in person_id_cols:
        cols = [id_col] + doi_base_present
        doi_df = df[cols].dropna(subset=["DOI", id_col]).drop_duplicates()
        doi_df = doi_df[(doi_df[id_col] != "") & (doi_df["DOI"] != "")]
        if not doi_df.empty:
            all_pairs.extend(dois_to_pairs(doi_df, HARVEST_SOURCE))

        if "ORGANIZATION_NAME" in df.columns:
            org_df = df[[id_col, "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
            org_df = org_df[(org_df[id_col] != "") & (org_df["ORGANIZATION_NAME"] != "")]
            if not org_df.empty:
                all_pairs.extend(entities_to_pairs(org_df, HARVEST_SOURCE))

    # UPSTREAM-EXTENSION: ROR <-> ORGANIZATION_NAME (upstream TODO in
    # the upstream Yoda harvester). ROR populated by
    # _extract_ror() in _flatten_row().
    if "ROR" in df.columns and "ORGANIZATION_NAME" in df.columns:
        ror_df = df[["ROR", "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        ror_df = ror_df[(ror_df["ROR"] != "") & (ror_df["ORGANIZATION_NAME"] != "")]
        if not ror_df.empty:
            all_pairs.extend(rors_to_pairs(ror_df, HARVEST_SOURCE))

    return all_pairs
