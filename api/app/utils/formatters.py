# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.schemas.entities import Member, Organization, Person, Publication
from app.utils.pagination import parse_year
from app.utils.text import clean_markup


# Legacy data can carry a '#uuid' disambiguation suffix on name values (added when
# multiple entities shared the same name). Strip it before displaying.
# Leading commas appear in some legacy "Lastname, Firstname" entries stored with a
# stray comma; strip those too so the display name is clean.
def clean_name(raw: str | None) -> str:
    if not raw:
        return ""
    name = raw.split("#")[0].strip()
    return name[1:].strip() if name.startswith(",") else name


def authors_by_doi_from_author_root_rows(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Aggregate ``find_author_roots_for_dois`` rows into deduplicated names per DOI."""
    by_doi: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for row in rows:
        doi = row.get("doi")
        if not doi:
            continue
        name = clean_name(row.get("rawName"))
        if not name:
            continue
        if doi not in by_doi:
            by_doi[doi] = []
            seen[doi] = set()
        key = name.casefold()
        if key in seen[doi]:
            continue
        seen[doi].add(key)
        by_doi[doi].append(name)
    return by_doi


# Publication titles (stored in the 'comment' property) can occasionally be returned
# as a list by Neo4j when a node has multiple values for the same property.
# Take the first non-empty string in that case. Returns None for blank/missing values
# so the frontend can distinguish "no title" from "empty title".
def clean_title(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        raw = raw[0] if raw and isinstance(raw[0], str) else None
    if isinstance(raw, str):
        # Publisher metadata embeds <sub>/<i> formatting and escaped entities
        # in ~2% of titles; strip to plain text before display/LLM use.
        return clean_markup(raw)
    return None


# Drop version entries without a usable DOI — they cannot be linked or used for abstract lookup.
# Returns None rather than [] when no valid versions exist so the Publication model omits
# the field entirely in the JSON response.
def _normalize_versions(raw_versions: Any) -> list[dict[str, Any]] | None:
    if not isinstance(raw_versions, list):
        return None
    versions: list[dict[str, Any]] = []
    for version in raw_versions:
        if not isinstance(version, dict):
            continue
        doi = version.get("doi")
        if not isinstance(doi, str) or not doi.strip():
            continue
        versions.append(
            {
                "doi": doi.strip(),
                "year": parse_year(version.get("year")),
                "category": version.get("category"),
            }
        )
    return versions or None


# sort_name is passed through from the Cypher row and stored on the model so cursor
# extraction can read the exact sort key that Cypher used, without recomputing it.
# It is excluded from serialisation (see Person/Member schema) so it never reaches the client.
def format_people(rows: list[dict[str, Any]]) -> list[Person]:
    result = []
    for row in rows:
        name = clean_name(row.get("rawName"))
        raw_sort_name = row.get("sort_name")
        sort_name = raw_sort_name if isinstance(raw_sort_name, str) else None
        raw_internal = row.get("is_internal")
        is_internal = bool(raw_internal) if raw_internal is not None else None
        raw_ext_org = row.get("external_org")
        external_organization = raw_ext_org if isinstance(raw_ext_org, str) and raw_ext_org else None
        result.append(Person(
            author_id=row["author_id"],
            name=name,
            sort_name=sort_name,
            is_internal=is_internal,
            external_organization=external_organization,
        ))
    return result


def format_members(rows: list[dict[str, Any]]) -> list[Member]:
    result = []
    for row in rows:
        name = clean_name(row.get("rawName"))
        raw_sort_name = row.get("sort_name")
        sort_name = raw_sort_name if isinstance(raw_sort_name, str) else None
        result.append(Member(author_id=row["author_id"], name=name, sort_name=sort_name))
    return result


def format_organizations(rows: list[dict[str, Any]]) -> list[Organization]:
    result = []
    for row in rows:
        raw_parents = row.get("parents")
        parents = (
            [p for p in raw_parents if isinstance(p, str) and p]
            if isinstance(raw_parents, list)
            else None
        )
        raw_current = row.get("is_current")
        result.append(
            Organization(
                organization_id=row["organization_id"],
                name=row["name"],
                is_internal=bool(row.get("is_internal", False)),
                parents=parents or None,
                org_type=row.get("org_type"),
                country=row.get("country"),
                is_current=bool(raw_current) if raw_current is not None else None,
                relation=row.get("relation"),
                sort_name=row.get("sort_name") if isinstance(row.get("sort_name"), str) else None,
            )
        )
    return result


def format_publications(rows: list[dict[str, Any]]) -> list[Publication]:
    return [
        Publication(
            doi=row["doi"],
            title=clean_title(row.get("title")),
            year=parse_year(row.get("year")),
            category=row.get("category"),
            venue=row.get("venue"),
            versions=_normalize_versions(row.get("versions")),
        )
        for row in rows
    ]
