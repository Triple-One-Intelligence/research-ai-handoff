# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import base64
import json
from typing import Any, TypeVar

from app.exceptions import InvalidCursorError
from app.schemas.connections import (
    DEFAULT_PUBLICATIONS_SORT,
    PUBLICATION_YEAR_MISSING_FALLBACK_ASC,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
    PUBLICATIONS_SORT_USES_YEAR_CURSOR,
    PublicationsSort,
)
from app.schemas.entities import Organization

# Keyset (seek) pagination overview
# ----------------------------------
# Instead of SKIP/OFFSET (which forces Neo4j to scan all preceding rows), we pass the
# sort key and unique id of the last item on the current page. The next query's WHERE
# clause continues from that position. This keeps query time constant regardless of page depth.
#
# The cursor is a base64url-encoded JSON dict so it is opaque and URL-safe for the client.
# Padding characters (=) are stripped on encode and restored on decode.


def encode_cursor(payload: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8").rstrip("=")


# Raises InvalidCursorError if the cursor is malformed or any required key is missing or empty.
# Returns an empty dict for a None/empty cursor, which represents the first page.
def decode_cursor(cursor: str | None, required_keys: tuple[str, ...]) -> dict[str, str]:
    """Decode and validate an opaque cursor payload.

    Args:
        required_keys: Keys that must exist and contain non-empty string values.

    Raises:
        InvalidCursorError: If decoding fails or required fields are missing/invalid.
    """
    if not cursor:
        return {}
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode((cursor + padding).encode("utf-8")).decode("utf-8")
        payload = json.loads(decoded)
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidCursorError("Invalid pagination cursor") from exc
    if not isinstance(payload, dict):
        raise InvalidCursorError("Invalid pagination cursor")
    values: dict[str, str] = {}
    for key in required_keys:
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            raise InvalidCursorError("Invalid pagination cursor")
        values[key] = value
    return values


# Convenience wrapper for the common two-key cursor (name + id).
# Returns (None, None) on a first-page request, which the Cypher WHERE clause
# interprets as "no cursor constraint" and returns from the beginning of the sort.
def decode_cursor_pair(
    cursor: str | None,
    first_key: str,
    second_key: str,
) -> tuple[str | None, str | None]:
    payload = decode_cursor(cursor, (first_key, second_key))
    return payload.get(first_key), payload.get(second_key)


# Publications use a more complex cursor than people/orgs because the sort order can be
# year-based or title-based, and both must handle publications without a year cleanly.
# Returns (sort_has_year, sort_year, sort_key, doi).
# sort_has_year is "1"/"0" — whether the last item had a parseable year.
# sort_year is only populated for year-based sorts; it is None for title sorts.
def decode_publication_cursor(
    cursor: str | None,
    sort: PublicationsSort,
) -> tuple[str | None, str | None, str | None, str | None]:
    if sort in PUBLICATIONS_SORT_USES_YEAR_CURSOR:
        payload = decode_cursor(cursor, ("sort_has_year", "sort_year", "sort_key", "doi"))
        return (
            payload.get("sort_has_year"),
            payload.get("sort_year"),
            payload.get("sort_key"),
            payload.get("doi"),
        )
    payload = decode_cursor(cursor, ("sort_has_year", "sort_key", "doi"))
    return (
        payload.get("sort_has_year"),
        None,
        payload.get("sort_key"),
        payload.get("doi"),
    )


def parse_year(raw: Any) -> int | None:
    # bool is a subclass of int in Python, so guard against it first to avoid
    # treating True as 1 or False as 0, which would produce nonsense year values.
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return int(raw)
        except ValueError:
            return None
    return None


# extract_people_cursor and extract_organization_cursor receive already-formatted model
# instances. They check len > limit rather than len > limit - 1 because the caller
# fetches limit + 1 items; the presence of the extra item is the "has next page" signal.


# sort_name is used in preference to name for the cursor value because it is the key
# Cypher actually sorts on (lowercased, comma-stripped). Using the display name would
# cause the keyset WHERE clause to miss rows that sort differently than they display.
def extract_people_cursor(people: list[Any], limit: int) -> str | None:
    if not people or len(people) <= limit or limit < 1:
        return None
    last = people[limit - 1]
    if not isinstance(last.author_id, str) or not last.author_id:
        return None
    name = last.sort_name if isinstance(last.sort_name, str) and last.sort_name else last.name
    if not isinstance(name, str) or not name.strip():
        return None
    return encode_cursor({"name": name, "author_id": last.author_id})


# Name is lowercased to match the sortName computed by Cypher (toLower).
def extract_organization_cursor(organizations: list[Organization], limit: int) -> str | None:
    if not organizations or len(organizations) <= limit or limit < 1:
        return None
    last = organizations[limit - 1]
    if not isinstance(last.organization_id, str) or not last.organization_id:
        return None
    if not isinstance(last.name, str) or not last.name.strip():
        return None
    # sort_name is the exact Cypher keyset value; on org pages it is a composite
    # (relation rank + name) so falling back to name.lower() would skip rows.
    sort_value = last.sort_name if isinstance(last.sort_name, str) and last.sort_name else last.name.lower()
    return encode_cursor({"name": sort_value, "organization_id": last.organization_id})


# extract_publication_cursor operates on raw Cypher rows (before format_publications converts
# them to Publication models) because it needs sort_key and year_group, which are internal
# sort fields that are not exposed in the public Publication schema.
#
# year_group is 1 when the publication has a parseable year, 0 otherwise. The Cypher ORDER BY
# always puts has-year items before no-year items (GROUP DESC), so the cursor must carry this
# flag to correctly position the next page when crossing the year/no-year boundary.
def extract_publication_cursor(
    rows: list[dict[str, Any]],
    limit: int,
    sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
) -> str | None:
    if not rows or len(rows) <= limit or limit < 1:
        return None
    last_row = rows[limit - 1]
    doi = last_row.get("doi")
    if not isinstance(doi, str) or not doi:
        return None
    raw_sort_key = last_row.get("sort_key")
    if not isinstance(raw_sort_key, str):
        return None
    sort_key = raw_sort_key.strip()
    if not sort_key:
        return None
    raw_yg = last_row.get("year_group")
    if raw_yg is None:
        return None
    has_year = "1" if raw_yg == 1 else "0"
    if sort in PUBLICATIONS_SORT_USES_YEAR_CURSOR:
        # Fall back to the sentinel value if the year is missing so the cursor stays
        # consistent with how Cypher sorted this row in the first place.
        sort_year = parse_year(last_row.get("year"))
        if sort_year is None:
            sort_year = (
                PUBLICATION_YEAR_MISSING_FALLBACK_DESC if sort == "year_desc" else PUBLICATION_YEAR_MISSING_FALLBACK_ASC
            )
        return encode_cursor(
            {
                "sort_has_year": has_year,
                "sort_year": str(sort_year),
                "sort_key": sort_key,
                "doi": doi,
            }
        )
    return encode_cursor({"sort_has_year": has_year, "sort_key": sort_key, "doi": doi})


# Slices the over-fetched list back to the requested page size.
# The extra item is intentionally left in the list until after cursor extraction —
# its presence is what signals that another page exists.
T = TypeVar("T")


def trim_page(items: list[T], limit: int) -> list[T]:
    if limit < 1:
        return []
    return items[:limit]
