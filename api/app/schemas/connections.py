# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Literal, TypedDict, get_args

from pydantic import BaseModel

from app.schemas.entities import Member, Organization, Person, Publication

EntityType = Literal["person", "organization"]

# outputs_desc sorts people by research-output count (busiest first); it only applies
# to people lists — organization lists fall back to name order for unknown values.
# shared_desc / recent_desc rank by the CO_AUTHORED edge (shared publications, most
# recent co-authorship year) and are only meaningful for collaborator listings.
NameSort = Literal["name_asc", "name_desc", "outputs_desc", "shared_desc", "recent_desc"]
PublicationsSort = Literal["year_desc", "year_asc", "title_asc", "title_desc"]

DEFAULT_PEOPLE_SORT: NameSort = "name_asc"
DEFAULT_PUBLICATIONS_SORT: PublicationsSort = "year_desc"
DEFAULT_ORGANIZATIONS_SORT: NameSort = "name_asc"

# Derived at import time from the Literal definitions so the valid sets never drift
# out of sync with the type annotations.
VALID_NAME_SORTS: set[NameSort] = set(get_args(NameSort))
VALID_PUBLICATIONS_SORTS: set[PublicationsSort] = set(get_args(PublicationsSort))

# Year-based sorts need the actual publication year in the cursor so the next page can
# continue from the correct position. Title-based sorts only need the title sort key
# and DOI, so they use a simpler cursor format. This set is used by the cursor encoder
# and decoder to decide which format to produce/expect.
PUBLICATIONS_SORT_USES_YEAR_CURSOR: frozenset[PublicationsSort] = frozenset(
    s for s in VALID_PUBLICATIONS_SORTS if s.startswith("year_")
)

# Sentinel values injected into Cypher as substitutes for a missing publication year.
# DESC fallback is -1 (sorts below all real years) so undated items sink to the bottom.
# ASC fallback is 999_999 (sorts above all real years) so undated items also sink to
# the bottom when the order is reversed. Both ensure consistent UX regardless of sort direction.
PUBLICATION_YEAR_MISSING_FALLBACK_DESC = -1
PUBLICATION_YEAR_MISSING_FALLBACK_ASC = 999_999
# During deduplication, the newest version of a publication is chosen as representative.
# Using the DESC fallback (-1) means undated versions never displace a dated one.
PUBLICATION_YEAR_DEDUP_FALLBACK = PUBLICATION_YEAR_MISSING_FALLBACK_DESC
# Generous bounds accepted from query params — real data validation is Cypher's job.
PUBLICATION_YEAR_QUERY_MIN = 0
PUBLICATION_YEAR_QUERY_MAX = 3000


class PublicationsResult(TypedDict):
    publications: list[Publication]
    cursor: str | None


class ConnectionsPayload(TypedDict):
    collaborators: list[Person]
    publications: list[Publication]
    organizations: list[Organization]
    members: list[Member]
    publications_cursor: str | None


class Connections(BaseModel):
    entity_id: str
    entity_type: EntityType
    collaborators: list[Person]
    publications: list[Publication]
    organizations: list[Organization]
    members: list[Member]
    collaborators_cursor: str | None = None
    publications_cursor: str | None = None
    organizations_cursor: str | None = None
    members_cursor: str | None = None


class HighlightsResponse(BaseModel):
    """Ranked context entities used by the LLM pipeline — returned for entity-mention detection."""
    organizations: list[Organization]
    people: list[Person]


class PageResponse(BaseModel):
    entity_id: str
    entity_type: EntityType
    cursor: str | None = None


class CollaboratorsResponse(PageResponse):
    collaborators: list[Person]


class PublicationsResponse(PageResponse):
    publications: list[Publication]


class OrganizationsResponse(PageResponse):
    organizations: list[Organization]


class MembersResponse(PageResponse):
    members: list[Member]


class SectionCount(BaseModel):
    """Capped count for a single right-panel section.

    `capped=True` means the real count is at least `count + 1` — the cypher
    short-circuits at COUNT_CAP so we never enumerate huge member lists. The
    frontend renders this as e.g. "500+" instead of an exact number.
    """
    count: int
    capped: bool


class ConnectionsCountsResponse(BaseModel):
    entity_id: str
    entity_type: EntityType
    collaborators: SectionCount
    publications: SectionCount
    organizations: SectionCount
    members: SectionCount
