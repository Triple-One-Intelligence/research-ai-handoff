# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
Pure (Elsevier CRIS) harvester.

Harvests persons, research outputs, datasets, and press media from Pure.
All fetches go through `fetcher.fetch_pure`, so every payload is captured in
the bronze raw store — that capture is the harvest's actual product (see
`sink.py`); the inline parsers only validate and count.

Pure harvest order matters:
1. Organizations (needed by persons parser)
2. Persons
3. Research outputs (per year, parallelized)
4. Datasets, press media (parallel)

# UPSTREAM-PARITY: The inline _parse_persons_inline /
# _parse_resouts_inline / _harvest_organizations functions are clean-room
# Python reimplementations of upstream parse_pure_persons / parse_pure_entities
# / parse_pure_organizations with the same field coverage and the same
# linking behaviour. Two earlier "improvements" — (a) keeping ended sub-orgs
# in org_info so historical staff associations resolve, and (b) falling back
# to a person's most recent historical staffOrgAssoc when none were current
# — were removed because they promoted time-bounded "was at org X" facts
# into time-unbounded "is at org X" edges, producing permanently wrong
# attributions (e.g. linking the upstream harvester's author to a hydrogeology department
# because of a ended historical association). Upstream's stricter behaviour
# (drop ended orgs, orphan persons with only historical staff ties) is the
# correct default — any downstream consumer that needs employment history
# should derive it from per-publication affiliations instead.
# Retained: the count-then-fetch strategy in harvest_pure() (one cheap count
# call per year before launching the parallel page fetches) makes a stable
# progress bar denominator instead of one that jumps as years come online.
"""

import asyncio
import logging
from pathlib import PurePath

import pandas as pd

from .config import (
    MAX_RECORDS_PER_SOURCE, ORGANIZATION, PURE_API_KEY, PURE_URL, SOURCE_PURE,
    YEAR_FIRST, YEAR_LAST,
)
from .fetcher import fetch_pure
from .sink import HarvestSink
from .progress import SourceProgress

log = logging.getLogger("harvest.pure")

HARVEST_SOURCE = "Pure"
PURE_CHUNKSIZE = 500

# Pure API versions
PURE_API_READ = "ws/api/524"
PURE_API_CRUD = "ws/api"

# Field selections for Pure READ API
PURE_PERSONS_FIELDS = {
    "fields": [
        "uuid", "name.*", "orcid", "visibility.key",
        "ids.value.*", "ids.type.*",
        "staffOrganisationAssociations.period.*",
        "staffOrganisationAssociations.organisationalUnit.uuid",
        # profilePhotos[].url gives the canonical photo for the person on
        # the Pure portal. We store the first one as `url_other` on the
        # PURE_ID_PERS node so the frontend can render an avatar.
        "profilePhotos.*",
    ]
}

PURE_RESOUTS_FIELDS_BASE = {
    "fields": [
        "uuid", "title.value", "confidential", "type.uri",
        "openAccessPermission.*", "visibility.key",
        "workflow.workflowStep",
        "publicationStatuses.current",
        "publicationStatuses.publicationDate.*",
        "publicationStatuses.publicationStatus.uri",
        "personAssociations.*",
        "electronicVersions.doi",
        "electronicVersions.accessType.*",
        "electronicVersions.licenseType.*",
    ]
}

PURE_ORGS_FIELDS = {
    "fields": [
        "uuid", "name.*", "type.*", "parents.*",
        "period.endDate", "visibility.key",
    ]
}

# Number of years before YEAR_FIRST to still include a person whose
# staff association ended (matches the upstream harvester's PURE_PERSONS_INCLUDE_YEARS_BEFORE).
PURE_PERSONS_INCLUDE_YEARS_BEFORE = 5

# Mapping from Pure researchoutput type URIs to upstream categories.
# Mirrors RESEARCHRESULT_CATEGORY_MAPPING_PURE in upstream.
_RR_PFX = "/dk/atira/pure/researchoutput/researchoutputtypes/"
RESEARCHRESULT_CATEGORY_MAPPING_PURE = {
    _RR_PFX + "bookanthology/anthology": "book",
    _RR_PFX + "bookanthology/book": "book",
    _RR_PFX + "bookanthology/commissioned": "book",
    _RR_PFX + "bookanthology/inaugural": "book",
    _RR_PFX + "bookanthology/registered_report": "registered report",
    _RR_PFX + "bookanthology/valedictory": "book",
    _RR_PFX + "contributiontobookanthology/case_note": "memorandum",
    _RR_PFX + "contributiontobookanthology/chapter": "book chapter",
    _RR_PFX + "contributiontobookanthology/commissioned": "book chapter",
    _RR_PFX + "contributiontobookanthology/conference": "book chapter",
    _RR_PFX + "contributiontobookanthology/entry": "entry for encyclopedia or dictionary",
    _RR_PFX + "contributiontobookanthology/foreword": "abstract",
    _RR_PFX + "contributiontoconference/abstract": "abstract",
    _RR_PFX + "contributiontoconference/other": "conference article",
    _RR_PFX + "contributiontoconference/paper": "conference article",
    _RR_PFX + "contributiontoconference/poster": "poster",
    _RR_PFX + "contributiontojournal/abstract": "abstract",
    _RR_PFX + "contributiontojournal/article": "journal article",
    _RR_PFX + "contributiontojournal/book": "book",
    _RR_PFX + "contributiontojournal/case_note": "memorandum",
    _RR_PFX + "contributiontojournal/comment": "memorandum",
    _RR_PFX + "contributiontojournal/conferencearticle": "conference article",
    _RR_PFX + "contributiontojournal/editorial": "editorial",
    _RR_PFX + "contributiontojournal/erratum": "memorandum",
    _RR_PFX + "contributiontojournal/letter": "letter to the editor",
    _RR_PFX + "contributiontojournal/scientific": "journal article",
    _RR_PFX + "contributiontojournal/shortsurvey": "journal article",
    _RR_PFX + "contributiontojournal/special": "journal article",
    _RR_PFX + "contributiontojournal/systematicreview": "review",
    _RR_PFX + "memorandum/academicmemorandum": "memorandum",
    _RR_PFX + "methoddescription": "method description",
    _RR_PFX + "nontextual/artefact": "artefact",
    _RR_PFX + "nontextual/database": "data set",
    _RR_PFX + "nontextual/design": "design",
    _RR_PFX + "nontextual/digitalorvisualproducts": "digital or visual product",
    _RR_PFX + "nontextual/exhibition": "exhibition or performance",
    _RR_PFX + "nontextual/performance": "exhibition or performance",
    _RR_PFX + "nontextual/software": "software",
    _RR_PFX + "nontextual/web": "website or web publication",
    _RR_PFX + "othercontribution/other": "other contribution",
    _RR_PFX + "patent/patent": "patent",
    _RR_PFX + "thesis/doc1": "PhD thesis",
    _RR_PFX + "thesis/doc2": "PhD thesis",
    _RR_PFX + "thesis/doc3": "PhD thesis",
    _RR_PFX + "thesis/doc4": "PhD thesis",
    _RR_PFX + "thesis/engd_thesis": "PhD thesis",
    _RR_PFX + "workingpaper/discussionpaper": "preprint",
    _RR_PFX + "workingpaper/preprint": "preprint",
    _RR_PFX + "workingpaper/workingpaper": "preprint",
}

_DS_PFX = "/dk/atira/pure/dataset/datasettypes/dataset/"
DATASET_CATEGORY_MAPPING_PURE = {
    _DS_PFX + "dataset": "data set",
    _DS_PFX + "software": "software",
}

# Mapping from Pure identifier-type names (from ids[].type.term) to upstream
# person-identifier column names. Pure exposes the type as a localized string
# (e.g. "Scopus Author ID"), so we match on a normalized form.
_PURE_ID_TYPE_MAPPING = {
    "scopus author id": "SCOPUS_AUTHOR_ID",
    "isni": "ISNI",
    "researcher id": "RESEARCHER_ID",
    "researcherid": "RESEARCHER_ID",
    "researcherid (web of science)": "RESEARCHER_ID",
    "digital author id": "DIGITAL_AUTHOR_ID",
    "digital author id (dai)": "DIGITAL_AUTHOR_ID",
    "dai": "DIGITAL_AUTHOR_ID",
    "employee id": "EMPLOYEE_ID",
    "employeeid": "EMPLOYEE_ID",
    "orcid": "ORCID",
}


def _safe_dict(obj) -> dict:
    return obj if isinstance(obj, dict) else {}


def _safe_list(obj) -> list:
    if isinstance(obj, list):
        return obj
    if obj is None:
        return []
    return [obj]


def _localized_text(obj) -> str:
    """Pure READ API often nests strings as {'text': [{'value': '...'}]}.
    Return the first available value, or '' if not present."""
    if not obj:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        # {'value': '...'}
        if "value" in obj and isinstance(obj["value"], str):
            return obj["value"]
        # {'text': [{'value': '...'}, ...]}
        text = obj.get("text")
        if isinstance(text, list) and text:
            first = text[0]
            if isinstance(first, dict) and isinstance(first.get("value"), str):
                return first["value"]
        # {'en_GB': '...'}
        for v in obj.values():
            if isinstance(v, str) and v:
                return v
    return ""


async def harvest_pure(writer: HarvestSink, progress: SourceProgress):
    """Harvest all data from Pure for the configured organization.

    Order: orgs -> persons -> research outputs (parallel years) -> datasets + press media.
    """
    progress.set_phase("configuring")
    org = ORGANIZATION

    pure_url = PURE_URL
    pure_api_key = PURE_API_KEY

    if not pure_url or not pure_api_key:
        log.warning("Pure not configured for organization %s, skipping", org)
        progress.set_phase("skipped")
        return

    headers = {
        "Accept": "application/json",
        "api-key": pure_api_key,
    }

    # Determine API version (try READ API first)
    api_base = f"{pure_url}/{PURE_API_READ}"

    log.info("Harvesting Pure for %s from %s", org, pure_url)

    # Pre-count all endpoints so the progress bar has a stable denominator
    # from the start. Each Pure endpoint returns {"count": N, ...} on a
    # size=1 request, so these are cheap.
    progress.set_phase("counting")

    years = list(range(int(YEAR_FIRST), int(YEAR_LAST) + 1))

    def _count_endpoint(url: str, body: dict | None = None) -> int:
        import requests as _req
        try:
            r = _req.post(url, params={"size": 1, "offset": 0},
                          headers=headers, json=body or {}, timeout=30)
            r.raise_for_status()
            return int((r.json() or {}).get("count") or 0)
        except Exception:
            return 0

    def _count_resouts_year(year: int) -> int:
        body = dict(PURE_RESOUTS_FIELDS_BASE)
        body["publishedBeforeDate"] = f"{year}-12-31"
        body["publishedAfterDate"] = f"{year}-01-01"
        return _count_endpoint(f"{api_base}/research-outputs", body)

    count_tasks = {
        "persons": asyncio.to_thread(_count_endpoint, f"{api_base}/persons",
                                     PURE_PERSONS_FIELDS),
        "datasets": asyncio.to_thread(_count_endpoint, f"{api_base}/datasets",
                                      {"fields": ["uuid"]}),
        "press_media": asyncio.to_thread(
            _count_endpoint, f"{api_base}/press-media",
            {"period": {
                "startDate": {"day": "1", "month": "1", "year": YEAR_FIRST},
                "endDate": {"day": "31", "month": "12", "year": YEAR_LAST},
            }}),
        "projects": asyncio.to_thread(_count_endpoint, f"{api_base}/projects",
                                      PURE_PROJECTS_FIELDS),
    }
    resout_count_tasks = [asyncio.to_thread(_count_resouts_year, y) for y in years]

    # Run all counts in parallel
    all_counts = await asyncio.gather(
        *count_tasks.values(), *resout_count_tasks, return_exceptions=True,
    )
    endpoint_counts = {}
    for key, val in zip(count_tasks.keys(), all_counts[:len(count_tasks)]):
        endpoint_counts[key] = val if isinstance(val, int) else 0
    resout_year_counts = [
        c if isinstance(c, int) else 0 for c in all_counts[len(count_tasks):]
    ]

    total_all = (endpoint_counts["persons"] + sum(resout_year_counts)
                 + endpoint_counts["datasets"] + endpoint_counts["press_media"]
                 + endpoint_counts["projects"])
    progress.set_total(total_all)
    log.info("Pure pre-count: persons=%d resouts=%d datasets=%d media=%d projects=%d total=%d",
             endpoint_counts["persons"], sum(resout_year_counts),
             endpoint_counts["datasets"], endpoint_counts["press_media"],
             endpoint_counts["projects"], total_all)
    for y, c in zip(years, resout_year_counts):
        log.info("Pure resouts year %d count: %d", y, c)

    # Phase 1: Organizations (needed by persons parser)
    progress.set_phase("fetching orgs")
    log.info("Pure: fetching organization hierarchy")
    progress.inc_inflight()
    try:
        org_info = await asyncio.to_thread(
            _harvest_organizations, api_base, headers
        )
    except Exception:
        log.exception("Pure organization harvest failed")
        progress.add_error()
        progress.set_phase("error")
        return
    finally:
        progress.dec_inflight()

    # Phase 2: Persons
    progress.set_phase("fetching persons")
    photo_urls: dict[str, str] = {}
    try:
        def _persons_page(n: int, total: int):
            progress.add_fetched(n)

        progress.inc_inflight()
        try:
            persons_df = await asyncio.to_thread(
                _harvest_persons, api_base, headers, org_info,
                _persons_page,
                photo_urls,
            )
        finally:
            progress.dec_inflight()
        if persons_df is not None and not persons_df.empty:
            progress.set_phase("inserting persons")
            pairs = await asyncio.to_thread(_persons_to_pairs, persons_df)
            await writer.add_many(pairs)
            # `len(persons_df)` is the dataframe row count (one row per
            # identifier × per org link), not the person count. Use
            # distinct PURE_ID_PERS for inserted progress so the dashboard
            # matches `fetched` (API record count).
            distinct_persons = (
                int(persons_df["PURE_ID_PERS"].nunique())
                if "PURE_ID_PERS" in persons_df.columns
                else len(persons_df)
            )
            progress.add_inserted(distinct_persons)
            if photo_urls:
                log.info("Pure: parsed %d profile photo URLs", len(photo_urls))
    except Exception:
        log.exception("Pure persons harvest failed")
        progress.add_error()

    # Phase 3: Research outputs (per year, parallel)
    # Counts were already fetched in the pre-count phase above.
    counts = resout_year_counts
    total_resouts = sum(counts)

    progress.set_phase("fetching resouts")
    sem = asyncio.Semaphore(3)

    def _make_resout_page_cb():
        # Page callback that ONLY adds to fetched. Total was set above.
        def cb(n: int, _total: int):
            progress.add_fetched(n)
        return cb

    async def _harvest_resouts_year(year: int):
        async with sem:
            progress.inc_inflight()
            try:
                return await asyncio.to_thread(
                    _harvest_resouts_for_year, api_base, headers, year,
                    _make_resout_page_cb(),
                    org_info,
                )
            finally:
                progress.dec_inflight()

    resout_tasks = [_harvest_resouts_year(y) for y in years]
    resout_results = await asyncio.gather(*resout_tasks, return_exceptions=True)

    progress.set_phase("inserting resouts")
    for year, result in zip(years, resout_results):
        if isinstance(result, Exception):
            log.exception("Pure resouts year %d failed: %s", year, result)
            progress.add_error()
            continue
        if result is not None and not result.empty:
            # NOTE: do NOT call add_fetched here. The page callback during
            # the fetch already incremented `fetched` with the actual API
            # record count. `len(result)` is the dataframe row count, which
            # is many times larger (one row per author × per institution).
            try:
                pairs = await asyncio.to_thread(_resouts_to_pairs, result)
                await writer.add_many(pairs)
                # Credit the year's records to inserted progress as we hand
                # them off. add_many returns after spawning concurrent flush
                # tasks (it doesn't wait for them); writer.close() at the
                # end of the pipeline blocks until all writes are persisted.
                progress.add_inserted(counts[years.index(year)])
            except Exception:
                log.exception("Pure insert failed for year %d", year)
                progress.add_error()

    # Phase 4: Datasets + press media (parallel)
    progress.set_phase("fetching datasets+media")
    dataset_task = asyncio.to_thread(
        _harvest_datasets, api_base, headers,
        org_info,
    )
    media_task = asyncio.to_thread(
        _harvest_press_media, api_base, headers,
        org_info,
    )

    datasets_result, media_result = await asyncio.gather(
        dataset_task, media_task, return_exceptions=True
    )

    progress.set_phase("inserting datasets+media")
    for name, result in [("datasets", datasets_result), ("press media", media_result)]:
        if isinstance(result, Exception):
            log.exception("Pure %s harvest failed: %s", name, result)
            progress.add_error()
        elif result is not None and not result.empty:
            try:
                pairs = await asyncio.to_thread(_resouts_to_pairs, result)
                await writer.add_many(pairs)
                # Use distinct DOI count (API record count) instead of
                # dataframe row count for both fetched and inserted
                # progress, so the dashboard matches reality.
                distinct = (
                    int(result["DOI"].dropna().astype(str).nunique())
                    if "DOI" in result.columns
                    else len(result)
                )
                if distinct == 0:
                    distinct = result["PURE_ID_PERS"].nunique() \
                        if "PURE_ID_PERS" in result.columns else len(result)
                progress.add_fetched(distinct)
                progress.add_inserted(distinct)
            except Exception:
                log.exception("Pure %s insert failed", name)
                progress.add_error()

    # Phase 5: Projects (category 'project', linked to persons + orgs + DOIs)
    # UPSTREAM-PARITY: mirrors upstream the upstream Pure harvester
    # its project parsers. We reuse the same
    # org_info hierarchy we built in Phase 1 so participants' organizational
    # units resolve to the full parent chain — same behavior as persons.
    progress.set_phase("fetching projects")
    try:
        # Pre-build a DOI lookup from the research-output frames we just
        # parsed, so "relatedResearchOutputs" can link by DOI when available.
        resout_uuid_to_doi: dict[str, str] = {}
        for r in resout_results:
            if isinstance(r, Exception) or r is None or getattr(r, "empty", True):
                continue
            if "PURE_ID_RESOUT" in r.columns and "DOI" in r.columns:
                for _, row in r[["PURE_ID_RESOUT", "DOI"]].dropna().iterrows():
                    k = str(row["PURE_ID_RESOUT"]).strip()
                    v = str(row["DOI"]).strip()
                    if k and v:
                        resout_uuid_to_doi[k] = v

        progress.inc_inflight()
        try:
            projects_df = await asyncio.to_thread(
                _harvest_projects, api_base, headers, org_info, resout_uuid_to_doi,
            )
        finally:
            progress.dec_inflight()

        if projects_df is not None and not projects_df.empty:
            progress.set_phase("inserting projects")
            pairs = await asyncio.to_thread(_projects_to_pairs, projects_df)
            await writer.add_many(pairs)
            # Use distinct project count for progress.
            if "PURE_ID_PROJECT" in projects_df.columns:
                distinct = int(projects_df["PURE_ID_PROJECT"].nunique())
            else:
                distinct = len(projects_df)
            progress.add_fetched(distinct)
            progress.add_inserted(distinct)
            log.info("Pure: inserted %d project rows (%d distinct)",
                     len(projects_df), distinct)
    except Exception:
        log.exception("Pure projects harvest failed (continuing)")
        progress.add_error()

    progress.set_phase("done")
    log.info("Pure harvest complete")


# ---------------------------------------------------------------------------
# UPSTREAM-PARITY: Pure projects harvest.
# Ports the upstream Pure harvester's parse_pure_projects /
# its project parser into our DataFrame → NodePair flow.
# ---------------------------------------------------------------------------
PURE_PROJECTS_FIELDS = {
    "fields": [
        "uuid", "period.*", "confidential", "title.*", "status.*",
        "visibility.key", "workflow.workflowStep.*", "descriptions.*",
        "ids.*",
        "participants.person.uuid.*",
        "participants.organisationalUnits.uuid.*",
        "relatedResearchOutputs.uuid.*",
        "relatedResearchOutputs.type.*",
        "relatedProjects.project.uuid.*",
    ]
}


def _parse_projects_inline(harvest_data: list, org_info: dict | None = None,
                           resout_uuid_to_doi: dict | None = None):
    """Pure projects parser — mirrors upstream parse_pure_projects()."""
    org_info = org_info or {}
    resout_uuid_to_doi = resout_uuid_to_doi or {}
    rows: list[dict] = []

    for item in harvest_data:
        uuid = item.get("uuid") or ""
        if not uuid:
            continue
        if item.get("confidential"):
            continue
        title = ""
        title_obj = item.get("title")
        if isinstance(title_obj, dict):
            title = _localized_text(title_obj)
        if not title:
            continue

        vis_key = _safe_dict(item.get("visibility")).get("key", "")
        # UU Pure projects have visibility BACKEND (not FREE). Accept
        # BACKEND for UU; other tenants require FREE.
        if vis_key and vis_key != "FREE":
            if ORGANIZATION != "UU":
                continue

        period = _safe_dict(item.get("period"))
        start = str(period.get("startDate") or "")[:10]
        end = str(period.get("endDate") or "")[:10]
        period_desc = ""
        if start:
            period_desc += f"started: {start}, "
        else:
            period_desc += "not started, "
        period_desc += f"ended: {end}" if end else "not ended"
        title_full = f"{title} ({period_desc})"
        status = _safe_dict(item.get("status")).get("key") or ""
        if status:
            title_full += f" ({status.lower()})"
        title_full = f"{ORGANIZATION} {title_full}"
        year = start[:4] or end[:4] or ""

        # Collect description (longest 'descriptions[].value' string).
        description = ""
        for d in _safe_list(item.get("descriptions")):
            if not isinstance(d, dict):
                continue
            v = _localized_text(d.get("value") or d)
            if v and len(v) > len(description):
                description = v

        base = {
            "PURE_ID_PROJECT": uuid,
            "PURE_PROJECT_TITLE": title_full,
            "PURE_PROJECT_DESC": description,
            "YEAR": year,
        }

        participants = _safe_list(item.get("participants"))
        for p in participants:
            if not isinstance(p, dict):
                continue
            person_uuid = _safe_dict(p.get("person")).get("uuid") or ""
            if person_uuid:
                rows.append({**base, "PURE_ID_PERS": person_uuid})
            orgs = _safe_list(p.get("organisationalUnits"))
            for org_ref in orgs:
                org_uuid = _safe_dict(org_ref).get("uuid") or ""
                if not org_uuid or org_uuid not in org_info:
                    continue
                for org_name in org_info[org_uuid]:
                    if org_name:
                        rows.append({**base, "ORGANIZATION_NAME": org_name})

        for resout in _safe_list(item.get("relatedResearchOutputs")):
            if not isinstance(resout, dict):
                continue
            resout_uuid = resout.get("uuid") or ""
            if not resout_uuid:
                continue
            doi = resout_uuid_to_doi.get(resout_uuid, "")
            if doi:
                rows.append({**base, "DOI": doi})
            else:
                rows.append({**base, "PURE_ID_RESOUT": resout_uuid})

        for related in _safe_list(item.get("relatedProjects")):
            if not isinstance(related, dict):
                continue
            rp_uuid = _safe_dict(related.get("project")).get("uuid") or ""
            if rp_uuid:
                rows.append({**base, "PURE_ID_PROJECT_RELATED": rp_uuid})

    if not rows:
        return None
    df = pd.DataFrame(rows)
    df.drop_duplicates(inplace=True, ignore_index=True)
    return df


def _harvest_projects(api_base: str, headers: dict, org_info: dict,
                      resout_uuid_to_doi: dict):
    """Fetch and parse Pure projects. Mirrors _harvest_persons/_harvest_resouts
    in shape: use the upstream harvester's harvester if available, otherwise inline fetch.
    """
    url = f"{api_base}/projects"
    harvest_data = fetch_pure(
        url=url,
        headers=headers,
        body=PURE_PROJECTS_FIELDS,
        chunksize=PURE_CHUNKSIZE,
    )
    if not harvest_data:
        return None
    return _parse_projects_inline(harvest_data, org_info, resout_uuid_to_doi)


def _projects_to_pairs(df) -> list:
    """Convert the projects DataFrame into NodePairs.

    We emit:
      - PURE_ID_PROJECT (category='project') <-> PURE_ID_PERS (category='person')
      - PURE_ID_PROJECT <-> ORGANIZATION_NAME
      - PURE_ID_PROJECT <-> DOI  (category='journal article' by default fallback)
      - PURE_ID_PROJECT <-> PURE_ID_RESOUT
      - PURE_ID_PROJECT <-> PURE_ID_PROJECT (related projects)
    The first PURE_ID_PROJECT row also carries the title in `comment1`
    and the description in `history_event1` so the frontend project page
    has something to show.
    """
    from .sink import NodePair
    pairs: list = []
    if df is None or df.empty:
        return pairs

    # Pre-compute one (title, description, year) per project uuid.
    meta: dict[str, dict] = {}
    for _, r in df[["PURE_ID_PROJECT", "PURE_PROJECT_TITLE",
                    "PURE_PROJECT_DESC", "YEAR"]].fillna("").astype(str).iterrows():
        k = r["PURE_ID_PROJECT"]
        if k and k not in meta:
            meta[k] = {
                "title": r["PURE_PROJECT_TITLE"],
                "desc": r["PURE_PROJECT_DESC"],
                "year": r["YEAR"],
            }

    def _project_pair(proj_uuid: str, name2: str, cat2: str, value2: str,
                      **kw) -> NodePair:
        m = meta.get(proj_uuid, {})
        return NodePair(
            name1="PURE_ID_PROJECT", category1="project", value1=proj_uuid,
            comment1=m.get("title", ""),
            year1=m.get("year", ""),
            name2=name2, category2=cat2, value2=value2,
            source_event1=HARVEST_SOURCE, source_event2=HARVEST_SOURCE,
            **kw,
        )

    rec = df.fillna("").astype(str).to_dict(orient="records")
    for row in rec:
        p = row.get("PURE_ID_PROJECT", "")
        if not p:
            continue
        if row.get("PURE_ID_PERS"):
            pairs.append(_project_pair(
                p, "PURE_ID_PERS", "person", row["PURE_ID_PERS"]))
        if row.get("ORGANIZATION_NAME"):
            pairs.append(_project_pair(
                p, "ORGANIZATION_NAME", "organization", row["ORGANIZATION_NAME"]))
        if row.get("DOI"):
            pairs.append(_project_pair(
                p, "DOI", "journal article", row["DOI"]))
        if row.get("PURE_ID_RESOUT"):
            pairs.append(_project_pair(
                p, "PURE_ID_RESOUT", "journal article", row["PURE_ID_RESOUT"]))
        if row.get("PURE_ID_PROJECT_RELATED"):
            pairs.append(_project_pair(
                p, "PURE_ID_PROJECT", "project", row["PURE_ID_PROJECT_RELATED"]))
    return pairs


def _harvest_organizations(api_base: str, headers: dict) -> dict:
    """Harvest organization hierarchy from Pure.

    Returns dict mapping org uuid -> [own_name, parent_name, grandparent_name, ...].
    """
    url = f"{api_base}/organisational-units"
    harvest_data = fetch_pure(
        url=url, headers=headers, body=PURE_ORGS_FIELDS,
        chunksize=PURE_CHUNKSIZE,
    )
    if not harvest_data:
        log.warning("Pure: organization hierarchy fetch returned no data")
        return {}

    org_uuid_to_name: dict[str, str] = {}
    org_uuid_to_parent: dict[str, str] = {}

    for item in harvest_data:
        uuid = item.get("uuid") or ""
        if not uuid:
            continue
        # Skip non-public orgs.
        vis = _safe_dict(item.get("visibility")).get("key")
        if vis and vis != "FREE":
            continue
        # UPSTREAM-PARITY: skip orgs whose period.endDate is set. Ended
        # sub-organisations are not current affiliations, and keeping them
        # in org_info caused persons with historical staff ties to inherit
        # defunct department names as permanent attributions. Upstream
        # upstream drops them; we now match.
        period = _safe_dict(item.get("period"))
        if period.get("endDate"):
            continue
        type_uri = _safe_dict(item.get("type")).get("uri") or ""
        if not type_uri:
            continue
        name = _localized_text(item.get("name"))
        if not name:
            continue
        org_uuid_to_name[uuid] = name

        parents = _safe_list(item.get("parents"))
        if parents:
            parent_uuid = ""
            for p in parents:
                puuid = _safe_dict(p).get("uuid") or ""
                if puuid:
                    parent_uuid = puuid
                    break
            org_uuid_to_parent[uuid] = parent_uuid
        else:
            org_uuid_to_parent[uuid] = ""

    # Resolve full ancestor name list per uuid (own name first, then parents up the tree).
    result: dict[str, list[str]] = {}
    for uuid in org_uuid_to_name:
        names = [org_uuid_to_name[uuid]]
        cur = org_uuid_to_parent.get(uuid, "")
        depth = 0
        while cur and depth < 20:
            if cur in org_uuid_to_name:
                names.append(org_uuid_to_name[cur])
            cur = org_uuid_to_parent.get(cur, "")
            depth += 1
        result[uuid] = names

    log.info("Pure: parsed %d organizations into hierarchy", len(result))
    return result


def _harvest_persons(api_base: str, headers: dict, org_info: dict,
                     on_page=None, photo_urls: dict | None = None):
    """Harvest persons from Pure. If `photo_urls` is provided, the inline
    parser populates it with `pure_uuid -> profile photo URL`."""
    url = f"{api_base}/persons"
    harvest_data = fetch_pure(
        url=url,
        headers=headers,
        body=PURE_PERSONS_FIELDS,
        chunksize=PURE_CHUNKSIZE,
        on_page=on_page,
    )
    return _parse_persons_inline(harvest_data, org_info, photo_urls) if harvest_data else None


def _harvest_resouts_for_year(api_base: str, headers: dict, year: int,
                              on_page=None, org_info: dict | None = None):
    """Harvest research outputs for a single year from Pure."""
    body = dict(PURE_RESOUTS_FIELDS_BASE)
    body["publishedBeforeDate"] = f"{year}-12-31"
    body["publishedAfterDate"] = f"{year}-01-01"

    url = f"{api_base}/research-outputs"
    harvest_data = fetch_pure(
        url=url,
        headers=headers,
        body=body,
        chunksize=PURE_CHUNKSIZE,
        on_page=on_page,
    )
    return _parse_resouts_inline(harvest_data, mode="research-outputs",
                                  org_info=org_info) if harvest_data else None


def _harvest_datasets(api_base: str, headers: dict,
                      org_info: dict | None = None):
    """Harvest datasets from Pure."""
    url = f"{api_base}/datasets"
    harvest_data = fetch_pure(
        url=url,
        headers=headers,
        body={"fields": ["uuid", "title.value", "doi", "type.uri",
                         "personAssociations.*", "openAccessPermission.*",
                         "publicationDate.*", "confidential", "visibility.key"]},
        chunksize=PURE_CHUNKSIZE,
    )
    return _parse_resouts_inline(harvest_data, mode="datasets",
                                  org_info=org_info) if harvest_data else None


def _harvest_press_media(api_base: str, headers: dict,
                         org_info: dict | None = None):
    """Harvest press/media from Pure."""
    body = {
        "fields": ["uuid", "title.value", "type.uri",
                    "personAssociations.*",
                    "publicationStatuses.publicationDate.*"],
        "period": {
            "startDate": {"day": "1", "month": "1", "year": YEAR_FIRST},
            "endDate": {"day": "31", "month": "12", "year": YEAR_LAST},
        },
    }

    url = f"{api_base}/press-media"
    harvest_data = fetch_pure(
        url=url,
        headers=headers,
        body=body,
        chunksize=PURE_CHUNKSIZE,
    )
    return _parse_resouts_inline(harvest_data, mode="press-media",
                                  org_info=org_info) if harvest_data else None


# ---------------------------------------------------------------------------
# Inline parsers (clean-room ports of the upstream parse functions)
# ---------------------------------------------------------------------------

def _parse_persons_inline(harvest_data: list, org_info: dict | None = None,
                          photo_urls: dict | None = None):
    """Pure persons parser — parity with upstream parse_pure_persons().

    Extracts ALL person identifiers (not just ORCID), filters non-public
    visibility, walks staff-org associations and links each person to
    every parent in their org hierarchy. If `photo_urls` is provided,
    populates it with `pure_uuid -> first profile photo URL` so the caller
    can attach the picture URLs to PURE_ID_PERS nodes after the harvest.
    """
    org_info = org_info or {}
    year_start = int(YEAR_FIRST)
    rows: list[dict] = []

    for item in harvest_data:
        uuid = item.get("uuid") or ""
        if not uuid:
            continue

        # Visibility filter (matches upstream — only FREE/public)
        vis_key = _safe_dict(item.get("visibility")).get("key", "")
        if vis_key and vis_key != "FREE":
            continue

        base = {"PURE_ID_PERS": uuid}

        # Full name
        name_obj = _safe_dict(item.get("name"))
        last = name_obj.get("lastName") or ""
        first = name_obj.get("firstName") or ""
        if last:
            full_name = last + (f", {first}" if first else "")
            rows.append({**base, "FULL_NAME": full_name})

        # ORCID (top-level)
        orcid = item.get("orcid") or ""
        if orcid:
            rows.append({**base, "ORCID": orcid})

        # Profile photo: take the first photo URL Pure exposes for this person.
        if photo_urls is not None:
            for ph in _safe_list(item.get("profilePhotos")):
                if not isinstance(ph, dict):
                    continue
                purl = ph.get("url") or ""
                if purl:
                    photo_urls[uuid] = purl
                    break

        # All other identifiers from ids[]
        for ident in _safe_list(item.get("ids")):
            if not isinstance(ident, dict):
                continue
            value = _localized_text(ident.get("value"))
            type_obj = _safe_dict(ident.get("type"))
            type_name = _localized_text(type_obj.get("term") or type_obj)
            if not value or not type_name:
                continue
            col = _PURE_ID_TYPE_MAPPING.get(type_name.strip().lower())
            if col and col not in base:
                rows.append({**base, col: value})

        # Staff org associations -> link to every parent in hierarchy.
        # UPSTREAM-PARITY: only accept associations that are current or
        # recent (end_year within PURE_PERSONS_INCLUDE_YEARS_BEFORE of
        # YEAR_FIRST, or no end date at all). Persons whose only staff ties
        # are older than that cut-off receive zero org edges — the same
        # behaviour as upstream. A previous "fall back to the most
        # recent historical association" path was removed because it
        # promoted a past employment into a permanent current one, which
        # produced wrong attributions for anyone who had rotated through
        # multiple departments.
        accepted_org_uuids: list[str] = []

        for stafforg in _safe_list(item.get("staffOrganisationAssociations")):
            org_uuid = _safe_dict(_safe_dict(stafforg).get("organisationalUnit")).get("uuid") or ""
            if not org_uuid:
                continue
            period = _safe_dict(_safe_dict(stafforg).get("period"))
            enddate = period.get("endDate") or ""

            # If no end date, treat as "still active". Otherwise parse the
            # year and apply the upstream cut-off.
            try:
                end_year = int(str(enddate)[:4]) if enddate else 9999
            except ValueError:
                end_year = 9999

            if end_year >= (year_start - PURE_PERSONS_INCLUDE_YEARS_BEFORE):
                accepted_org_uuids.append(org_uuid)

        for org_uuid in accepted_org_uuids:
            if org_uuid not in org_info:
                continue
            for org_name in org_info[org_uuid]:
                if org_name:
                    rows.append({**base, "ORGANIZATION_NAME": org_name})

    if not rows:
        return None
    df = pd.DataFrame(rows)
    df.drop_duplicates(keep="first", inplace=True, ignore_index=True)
    return df


def _parse_resouts_inline(harvest_data: list, mode: str = "research-outputs",
                          org_info: dict | None = None):
    """Pure research-output / dataset / press-media parser — parity with
    upstream parse_pure_entities().

    - Skips confidential, non-FREE visibility, missing type, entryInProgress
      workflow.
    - For research outputs: requires a publicationStatuses entry where
      current==True and publicationStatus.uri ends in 'published'.
    - Maps Pure type URIs to upstream categories.
    - Pulls DOI / license / access from electronicVersions or
      openAccessPermission as appropriate.
    """
    rows: list[dict] = []

    for item in harvest_data:
        uuid = item.get("uuid") or ""
        if not uuid:
            continue

        # Title (try multiple shapes)
        title_obj = item.get("title")
        title = ""
        if isinstance(title_obj, dict):
            title = title_obj.get("value") or _localized_text(title_obj)
        elif isinstance(title_obj, str):
            title = title_obj
        if not title:
            # press-media fallback: references[0].title
            refs = _safe_list(item.get("references"))
            if refs:
                title = _localized_text(_safe_dict(refs[0]).get("title"))

        if item.get("confidential"):
            continue
        vis_key = _safe_dict(item.get("visibility")).get("key", "")
        if vis_key and vis_key != "FREE":
            continue

        type_uri = _safe_dict(item.get("type")).get("uri") or ""
        if not type_uri:
            continue

        workflow_step = _safe_dict(item.get("workflow")).get("workflowStep") or \
                        _safe_dict(item.get("workflow")).get("step") or ""
        if workflow_step == "entryInProgress":
            continue

        publication_year = ""
        if mode == "research-outputs":
            statuses = _safe_list(item.get("publicationStatuses"))
            if not statuses:
                continue
            published_found = False
            for ps in statuses:
                if not isinstance(ps, dict) or not ps.get("current"):
                    continue
                pdate = _safe_dict(ps.get("publicationDate"))
                pyear = pdate.get("year")
                if pyear:
                    publication_year = str(pyear)
                pstatus_uri = _safe_dict(ps.get("publicationStatus")).get("uri") or ""
                if pstatus_uri and PurePath(pstatus_uri).name == "published":
                    published_found = True
                    break
            if not published_found:
                continue
        elif mode == "datasets":
            publication_year = str(_safe_dict(item.get("publicationDate")).get("year") or "")
        elif mode == "press-media":
            refs = _safe_list(item.get("references"))
            if refs:
                publication_year = str(_safe_dict(refs[0]).get("date") or "")[:4]

        # License + access
        license_val = ""
        access = _localized_text(_safe_dict(item.get("openAccessPermission")).get("term"))

        # DOI
        doi = ""
        if mode == "research-outputs":
            for ev in _safe_list(item.get("electronicVersions")):
                if not isinstance(ev, dict):
                    continue
                d = ev.get("doi") or ""
                if d:
                    doi = d
                    license_val = _localized_text(_safe_dict(ev.get("licenseType")).get("term"))
                    access = _localized_text(_safe_dict(ev.get("accessType")).get("term"))
        elif mode == "datasets":
            doi = item.get("doi") or ""

        if doi:
            doi = doi.lower().strip()
            if doi.startswith("https://doi.org/"):
                doi = doi[len("https://doi.org/"):]

        # Map category
        if mode == "research-outputs":
            category = RESEARCHRESULT_CATEGORY_MAPPING_PURE.get(type_uri, "other contribution")
        elif mode == "datasets":
            category = DATASET_CATEGORY_MAPPING_PURE.get(type_uri, "data set")
        else:
            category = "press media"

        # Person associations
        persons = _safe_list(item.get("personAssociations"))
        if not persons:
            continue
        for pa in persons:
            if not isinstance(pa, dict):
                continue

            # internal / external / collaboration
            person_uuid = ""
            external_name = ""
            external_org_names: list[str] = []
            int_p = _safe_dict(pa.get("person"))
            ext_p = _safe_dict(pa.get("externalPerson"))
            coll = _safe_dict(pa.get("authorCollaboration"))
            is_internal = False
            if int_p.get("uuid"):
                person_uuid = int_p["uuid"]
                is_internal = True
            elif ext_p.get("uuid"):
                person_uuid = ext_p["uuid"]
                external_name = _localized_text(ext_p.get("name"))
                # UPSTREAM-PARITY+: iterate ALL externalOrganisations instead
                # of just the first one (upstream picks [0]).
                for ext_org in _safe_list(pa.get("externalOrganisations")):
                    nm = _localized_text(_safe_dict(ext_org).get("name"))
                    if nm and nm not in external_org_names:
                        external_org_names.append(nm)
            elif coll.get("uuid"):
                person_uuid = coll["uuid"]
                external_name = _localized_text(coll.get("name")) + f" ({ORGANIZATION} author collaboration)"
            else:
                continue

            base_row = {
                "PURE_ID_PERS": person_uuid,
                "TITLE": title,
                "YEAR": publication_year,
                "CATEGORY": category,
                "DOI": doi,
                "LICENSE": license_val or "",
                "ACCESS": access or "",
            }
            if external_name:
                base_row["FULL_NAME"] = external_name

            # name from internal-person association if available
            pa_name = _safe_dict(pa.get("name"))
            if not external_name and pa_name:
                last = pa_name.get("lastName") or ""
                first = pa_name.get("firstName") or ""
                if last:
                    base_row["FULL_NAME"] = last + (f", {first}" if first else "")

            # UPSTREAM-PARITY+: for internal persons, collect per-publication
            # organisationalUnits and link them (+ ancestors) as per-work
            # affiliation edges. Upstream upstream doesn't do this — internal
            # persons only get their current employment org from
            # parse_pure_persons. This closes the "Dept X then Dept Y" case
            # and is a candidate for upstream contribution.
            # UPSTREAM: upstream candidate — per-work affiliation org edges
            internal_org_names: list[str] = []
            if is_internal and org_info:
                for ou in _safe_list(pa.get("organisationalUnits")):
                    ou_uuid = _safe_dict(ou).get("uuid") or ""
                    if not ou_uuid or ou_uuid not in org_info:
                        continue
                    for ancestor in org_info[ou_uuid]:
                        if ancestor and ancestor not in internal_org_names:
                            internal_org_names.append(ancestor)

            # Emit one row per org (external or internal-per-work) so the
            # downstream DataFrame → NodePair pipeline creates an edge per
            # unique org name. If no orgs apply, still emit a base row.
            all_org_names = external_org_names + internal_org_names
            if all_org_names:
                for org_name in all_org_names:
                    row = dict(base_row)
                    row["ORGANIZATION_NAME"] = org_name
                    rows.append(row)
            else:
                rows.append(base_row)

    if not rows:
        return None
    df = pd.DataFrame(rows)
    df.drop_duplicates(keep="first", inplace=True, ignore_index=True)
    return df


# ---------------------------------------------------------------------------
# DataFrame → NodePair converters (for the harvest sink)
# ---------------------------------------------------------------------------

_PURE_PERSON_ID_COLS = [
    "PURE_ID_PERS", "ORCID", "FULL_NAME",
    "ISNI", "SCOPUS_AUTHOR_ID", "RESEARCHER_ID",
    "DIGITAL_AUTHOR_ID", "EMPLOYEE_ID",
]


def _persons_to_pairs(parsed_df) -> list:
    from .sink import persons_to_pairs, entities_to_pairs
    df = parsed_df.copy()
    pairs: list = []

    # Person identity pairs across all known identifier columns
    person_cols = [c for c in _PURE_PERSON_ID_COLS
                   if c in df.columns and df[c].notna().any() and (df[c] != "").any()]
    if len(person_cols) >= 2:
        person_df = df[person_cols].dropna(how="all").drop_duplicates()
        person_df = person_df[(person_df != "").any(axis=1)]
        if not person_df.empty:
            pairs.extend(persons_to_pairs(person_df, HARVEST_SOURCE))

    # Person -> organization links (full hierarchy)
    if "PURE_ID_PERS" in df.columns and "ORGANIZATION_NAME" in df.columns:
        org_df = df[["PURE_ID_PERS", "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        org_df = org_df[(org_df["PURE_ID_PERS"] != "") & (org_df["ORGANIZATION_NAME"] != "")]
        if not org_df.empty:
            pairs.extend(entities_to_pairs(org_df, HARVEST_SOURCE))

    return pairs


def _resouts_to_pairs(parsed_df) -> list:
    from .sink import persons_to_pairs, dois_to_pairs, entities_to_pairs
    df = parsed_df.copy()
    pairs: list = []

    # Person identity pairs (resouts include FULL_NAME for each association,
    # so we can connect PURE_ID_PERS <-> FULL_NAME).
    person_cols = [c for c in ["PURE_ID_PERS", "FULL_NAME"]
                   if c in df.columns and df[c].notna().any() and (df[c] != "").any()]
    if len(person_cols) >= 2:
        person_df = df[person_cols].dropna(how="all").drop_duplicates()
        person_df = person_df[(person_df != "").any(axis=1)]
        if not person_df.empty:
            pairs.extend(persons_to_pairs(person_df, HARVEST_SOURCE))

    # Person -> external organization
    if "PURE_ID_PERS" in df.columns and "ORGANIZATION_NAME" in df.columns:
        org_df = df[["PURE_ID_PERS", "ORGANIZATION_NAME"]].dropna(how="all").drop_duplicates()
        org_df = org_df[(org_df["PURE_ID_PERS"] != "") & (org_df["ORGANIZATION_NAME"] != "")]
        if not org_df.empty:
            pairs.extend(entities_to_pairs(org_df, HARVEST_SOURCE))

    # Person -> DOI
    if "DOI" in df.columns and "PURE_ID_PERS" in df.columns:
        doi_cols = [c for c in ["PURE_ID_PERS", "DOI", "TITLE", "YEAR",
                                "CATEGORY", "LICENSE", "ACCESS", "URL_OTHER"]
                    if c in df.columns]
        doi_df = df[doi_cols].dropna(subset=["DOI"]).drop_duplicates()
        doi_df = doi_df[(doi_df["DOI"] != "") & (doi_df["PURE_ID_PERS"] != "")]
        if not doi_df.empty:
            pairs.extend(dois_to_pairs(doi_df, HARVEST_SOURCE))

    return pairs
