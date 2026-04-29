# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.schemas.entities import Member, Organization, Person, Publication
from app.utils.pagination import parse_year


# Raw graph node values can contain a '#uuid' disambiguation suffix added by Ricgraph
# when multiple entities share the same name. Strip it before displaying.
# Leading commas appear in some legacy "Lastname, Firstname" entries stored with a
# stray comma; strip those too so the display name is clean.
def clean_name(raw: str | None) -> str:
    if not raw:
        return ""
    name = raw.split("#")[0].strip()
    return name[1:].strip() if name.startswith(",") else name


# Publication titles (stored in the 'comment' property) can occasionally be returned
# as a list by Neo4j when a node has multiple values for the same property.
# Take the first non-empty string in that case. Returns None for blank/missing values
# so the frontend can distinguish "no title" from "empty title".
def clean_title(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        if not raw:
            return None
        first = raw[0]
        return first.strip() or None if isinstance(first, str) else None
    if isinstance(raw, str):
        return raw.strip() or None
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
        result.append(Person(author_id=row["author_id"], name=name, sort_name=sort_name))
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
    return [Organization(organization_id=row["organization_id"], name=row["name"]) for row in rows]


def format_publications(rows: list[dict[str, Any]]) -> list[Publication]:
    return [
        Publication(
            doi=row["doi"],
            title=clean_title(row.get("title")),
            year=parse_year(row.get("year")),
            category=row.get("category"),
            versions=_normalize_versions(row.get("versions")),
        )
        for row in rows
    ]
