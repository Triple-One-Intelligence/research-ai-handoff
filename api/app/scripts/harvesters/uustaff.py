# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
UU staff pages harvester.

# UPSTREAM-PARITY: port of upstream the upstream UU-staff harvester.
# This module harvests the public UU staff portal JSON API and emits
# NodePairs for the HarvestSink. It is intentionally *self-contained*
# and *opt-in*: when UUSTAFF_URL is empty the harvester is skipped entirely
# (other tenants may not have a staff-pages site).

Extracted fields per staff record:
    UUSTAFF_PAGEID (+ url_main to the profile page)
    UUSTAFF_ID_PERS
    FULL_NAME
    EMAIL
    PHOTO_ID (+ url_main to the portrait)
    ORCID / LINKEDIN / GITHUB / TWITTER (from LinksSocialMedia)
    FACULTY / ORGANIZATION_NAME (from Positions[*].Level1)
    EXPERTISE_AREA / RESEARCH_AREA / SKILL
    POSITION (from Positions[*].Position)
"""

import asyncio
import logging
import pathlib
import re
from typing import Any

import pandas as pd
import requests

from .config import ORGANIZATION, UUSTAFF_URL
from .sink import (
    HarvestSink, NodePair,
    entities_to_pairs, persons_to_pairs,
)
from .progress import SourceProgress

log = logging.getLogger("harvest.uustaff")

HARVEST_SOURCE = "UU staff pages"

# Constants mirrored from the upstream script.
UUSTAFF_MAX_FACULTY_NR = 25
UUSTAFF_FACULTY_ENDPOINT = "/Public/GetEmployeesOrganogram?f="
UUSTAFF_EMPLOYEE_ENDPOINT = "/Public/getEmployeeData?page="
UUSTAFF_PHOTO_ENDPOINT = "/Public/GetImage?Employee="

UUSTAFF_FIELDS_TO_HARVEST = [
    "Email", "Expertises", "FocusAreas", "Id", "LinksSocialMedia",
    "NameShort", "Organisation", "PhotoUrl", "Positions", "Skills",
]

# ---------------------------------------------------------------------------
# HTTP helpers (blocking, run via asyncio.to_thread)
# ---------------------------------------------------------------------------

def _get_json(url: str, timeout: int = 60) -> Any:
    try:
        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        log.warning("UU staff: GET failed for %s: %s", url, e)
        return None


def _harvest_all_employees(base_url: str) -> list[dict]:
    """Walk every faculty and pull every employee JSON. Blocking."""
    base = base_url.rstrip("/")
    out: list[dict] = []
    for faculty_nr in range(UUSTAFF_MAX_FACULTY_NR):
        faculty_url = (
            f"{base}{UUSTAFF_FACULTY_ENDPOINT}{faculty_nr}&l=EN&fullresult=true"
        )
        page = _get_json(faculty_url)
        if not page or "Employees" not in page or not page["Employees"]:
            continue
        employees = page["Employees"] or []
        for emp in employees:
            emp_id = emp.get("Url") if isinstance(emp, dict) else None
            if not emp_id:
                continue
            emp_url = f"{base}{UUSTAFF_EMPLOYEE_ENDPOINT}{emp_id}&l=EN"
            emp_page = _get_json(emp_url)
            if not emp_page or "Employee" not in emp_page:
                continue
            record: dict[str, Any] = {
                "Employee_Url": f"{pathlib.PurePath(base).as_posix()}/{emp_id}"
            }
            for field in UUSTAFF_FIELDS_TO_HARVEST:
                val = emp_page["Employee"].get(field)
                if val in (None, [], ""):
                    continue
                record[field] = val
            out.append(record)
    return out


# ---------------------------------------------------------------------------
# Parser — closely mirrors upstream parse_uustaff_persons()
# ---------------------------------------------------------------------------

def _parse_uustaff(harvest: list[dict]) -> pd.DataFrame | None:
    if not harvest:
        return None

    rows: list[dict] = []
    for item in harvest:
        if "Employee_Url" not in item:
            continue
        emp_url = re.sub(r"https:/www", "https://www", str(item["Employee_Url"]))
        pageid = str(pathlib.PurePath(emp_url).name)
        if not pageid:
            continue

        base = {"UUSTAFF_PAGEID": pageid}
        base_row = {**base, "UUSTAFF_PAGEID_URL": emp_url}
        rows.append(base_row)

        if "Id" in item:
            rows.append({**base, "UUSTAFF_ID_PERS": str(item["Id"])})
        if "NameShort" in item:
            rows.append({**base, "FULL_NAME": str(item["NameShort"])})
        if "Email" in item:
            rows.append({**base, "EMAIL": str(item["Email"])})
        if "PhotoUrl" in item:
            photo = str(item["PhotoUrl"]).lower()
            photo = re.sub(r"^.*employee=", "", photo)
            photo = re.sub(r"&.*", "", photo)
            if photo:
                photo_url = f"{UUSTAFF_URL.rstrip('/')}{UUSTAFF_PHOTO_ENDPOINT}{photo}"
                rows.append({**base, "PHOTO_ID": photo, "PHOTO_URL": photo_url})

        for link in item.get("LinksSocialMedia") or []:
            if not isinstance(link, dict):
                continue
            name = (link.get("Name") or "").lower()
            url = link.get("Url") or ""
            if not name or not url:
                continue
            path_name = str(pathlib.PurePath(url).name)
            if "orcid" in name:
                rows.append({**base, "ORCID": path_name})
            elif "linkedin" in name or "linked-in" in name:
                rows.append({**base, "LINKEDIN": path_name})
            elif "github" in name:
                rows.append({**base, "GITHUB": path_name})
            elif "twitter" in name:
                rows.append({**base, "TWITTER": path_name})

        # Positions -> first non-UU Level1 as FACULTY.
        faculty = ""
        positions = item.get("Positions") or []
        for p in positions:
            if not isinstance(p, dict):
                continue
            lvl = (p.get("Level1") or "").strip()
            if lvl and lvl != "Universiteit Utrecht":
                faculty = f"{ORGANIZATION} {lvl}"
                break
            pos_title = (p.get("Position") or "").strip()
            if pos_title:
                rows.append({**base, "POSITION": pos_title})
        if faculty:
            rows.append({**base, "ORGANIZATION_NAME": faculty})

        for exp in item.get("Expertises") or []:
            if isinstance(exp, dict) and exp.get("Name"):
                rows.append({**base, "EXPERTISE_AREA": str(exp["Name"])})
        for fa in item.get("FocusAreas") or []:
            if isinstance(fa, dict) and fa.get("Name"):
                rows.append({**base, "RESEARCH_AREA": str(fa["Name"])})
        for sk in item.get("Skills") or []:
            if isinstance(sk, dict) and sk.get("Name"):
                rows.append({**base, "SKILL": str(sk["Name"])})

    if not rows:
        return None
    df = pd.DataFrame(rows)
    df = df.drop_duplicates()
    return df


# ---------------------------------------------------------------------------
# DataFrame → NodePair conversion
# ---------------------------------------------------------------------------

_PERSON_ID_COLS = [
    "UUSTAFF_PAGEID", "UUSTAFF_ID_PERS", "FULL_NAME", "EMAIL",
    "PHOTO_ID", "ORCID", "LINKEDIN", "GITHUB", "TWITTER",
]


def _to_pairs(df: pd.DataFrame) -> list[NodePair]:
    pairs: list[NodePair] = []

    # 1. Person identifiers (cross-product via persons_to_pairs helper).
    person_cols = [c for c in _PERSON_ID_COLS
                   if c in df.columns and df[c].notna().any()]
    if len(person_cols) >= 2:
        pdf = df[person_cols].fillna("").astype(str)
        pdf = pdf[(pdf != "").any(axis=1)]
        pdf = pdf.drop_duplicates()
        if not pdf.empty:
            pairs.extend(persons_to_pairs(pdf, HARVEST_SOURCE))

    # 2. Organization / faculty.
    if "UUSTAFF_PAGEID" in df.columns and "ORGANIZATION_NAME" in df.columns:
        sub = df[["UUSTAFF_PAGEID", "ORGANIZATION_NAME"]].fillna("").astype(str)
        sub = sub[(sub["UUSTAFF_PAGEID"] != "") & (sub["ORGANIZATION_NAME"] != "")]
        if not sub.empty:
            pairs.extend(entities_to_pairs(sub.drop_duplicates(), HARVEST_SOURCE))

    # 3. Also attach every staff-pages person to the top-level UU org so the
    #    institutional aggregation works even when Level1 was blank.
    if "UUSTAFF_PAGEID" in df.columns:
        sub = df[["UUSTAFF_PAGEID"]].fillna("").astype(str)
        sub = sub[sub["UUSTAFF_PAGEID"] != ""].drop_duplicates()
        if not sub.empty:
            sub = sub.copy()
            sub["ORGANIZATION_NAME"] = "UU Utrecht University"
            pairs.extend(entities_to_pairs(sub, HARVEST_SOURCE))

    # 4. Competence entities — EXPERTISE_AREA / RESEARCH_AREA / SKILL / POSITION.
    for ent_col in ("EXPERTISE_AREA", "RESEARCH_AREA", "SKILL", "POSITION"):
        if "UUSTAFF_PAGEID" in df.columns and ent_col in df.columns:
            sub = df[["UUSTAFF_PAGEID", ent_col]].fillna("").astype(str)
            sub = sub[(sub["UUSTAFF_PAGEID"] != "") & (sub[ent_col] != "")]
            if not sub.empty:
                pairs.extend(entities_to_pairs(sub.drop_duplicates(), HARVEST_SOURCE))

    # 5. Profile photo: set url_main on PHOTO_ID node via extra NodePair
    #    carrying url_main2. We tie it to the UUSTAFF_PAGEID so the edge
    #    lands with the rest of the identity cluster.
    if "PHOTO_ID" in df.columns and "PHOTO_URL" in df.columns:
        sub = df[["UUSTAFF_PAGEID", "PHOTO_ID", "PHOTO_URL"]].fillna("").astype(str)
        sub = sub[(sub["UUSTAFF_PAGEID"] != "") & (sub["PHOTO_ID"] != "")]
        for _, row in sub.drop_duplicates().iterrows():
            pairs.append(NodePair(
                name1="UUSTAFF_PAGEID", category1="person",
                value1=row["UUSTAFF_PAGEID"],
                name2="PHOTO_ID", category2="person",
                value2=row["PHOTO_ID"],
                url_main2=row.get("PHOTO_URL") or "",
                source_event1=HARVEST_SOURCE, source_event2=HARVEST_SOURCE,
            ))

    return pairs


# ---------------------------------------------------------------------------
# Entry point called from harvest_full.py
# ---------------------------------------------------------------------------

async def harvest_uustaff(writer: HarvestSink, progress: SourceProgress):
    """Harvest the UU staff pages portal. Skips cleanly when UUSTAFF_URL
    is not configured — intended for UU only; other tenants can leave it
    empty and the harvester is a no-op."""
    if not UUSTAFF_URL:
        progress.set_phase("skipped")
        log.info("UU staff: UUSTAFF_URL is empty, skipping")
        return

    progress.set_phase("fetching")
    progress.inc_inflight()
    try:
        harvest = await asyncio.to_thread(_harvest_all_employees, UUSTAFF_URL)
    except Exception:
        log.exception("UU staff harvest failed")
        progress.add_error()
        progress.set_phase("error")
        return
    finally:
        progress.dec_inflight()

    n = len(harvest)
    progress.set_total(n)
    progress.add_fetched(n)
    log.info("UU staff: fetched %d employee records", n)

    progress.set_phase("parsing")
    df = await asyncio.to_thread(_parse_uustaff, harvest)
    if df is None or df.empty:
        progress.set_phase("done")
        log.info("UU staff: nothing to insert")
        return

    progress.set_phase("inserting")
    pairs = await asyncio.to_thread(_to_pairs, df)
    await writer.add_many(pairs)
    progress.add_inserted(n)
    progress.set_phase("done")
    log.info("UU staff: inserted %d pairs from %d records", len(pairs), n)
