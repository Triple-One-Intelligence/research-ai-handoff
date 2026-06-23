# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any, Literal

from pydantic import BaseModel, Field


class Person(BaseModel):
    author_id: str
    name: str
    # sort_name holds the lowercased, comma-stripped name used by Cypher for keyset pagination.
    # It is excluded from serialisation because it is an internal cursor detail — the API
    # consumer only needs the display name. The pagination utilities read it before the list
    # is serialised and discarded.
    sort_name: str | None = Field(default=None, exclude=True)
    is_internal: bool | None = None
    external_organization: str | None = None
    # Collaboration metrics, populated for ranked collaborator lists (e.g. an org's
    # external collaborators): shared publication count and most-recent shared year.
    # None elsewhere. Let the right panel offer "most collaborations"/"most recent" sorts.
    shared_outputs: int | None = None
    last_collaboration_year: int | None = None


class Organization(BaseModel):
    organization_id: str
    name: str
    is_internal: bool = False
    # PART_OF ancestor chain, nearest first (e.g. ["Faculteit REBO", "Universiteit Utrecht"]),
    # so the UI can show where a unit sits instead of a bare name. Only populated for
    # the per-person organisations list.
    parents: list[str] | None = None
    org_type: str | None = None
    country: str | None = None
    # True when at least one affiliation period with this organisation is current.
    is_current: bool | None = None
    # Hierarchy direction on org pages: 'subunit' (listed org sits inside the viewed
    # one), 'parent' (the viewed org sits inside it) or 'partner' (connected via
    # shared researchers). None on person affiliation lists.
    relation: str | None = None
    # Cursor sort key (composite on org pages, where parents/sub-units rank before
    # partners); excluded from serialisation like Person.sort_name.
    sort_name: str | None = Field(default=None, exclude=True)


class Publication(BaseModel):
    doi: str
    title: str | None = None
    year: int | None = None
    category: str | None = None
    venue: str | None = None
    authors: list[str] = Field(default_factory=list)
    # versions lists the other DOI records that were merged into this representative publication
    # during deduplication (grouped by title or DOI). Each entry carries its own doi, year,
    # and category so the frontend can display or link to alternate versions.
    versions: list[dict[str, Any]] | None = None


# Member mirrors Person structurally but is kept as a distinct type to distinguish
# organisation members from person collaborators in the API response and service layer.
class Member(BaseModel):
    author_id: str
    name: str
    sort_name: str | None = Field(default=None, exclude=True)


class PublicationDetails(BaseModel):
    doi: str
    title: str | None = None
    year: int | None = None
    category: str | None = None
    venue: str | None = None
    abstract: str | None = None
    authors: list[str] = []


class AutocompleteSuggestion(BaseModel):
    id: str
    type: Literal["person", "organization"]
    name: str
    # False = external (non-UU) entity; the search dropdown marks these.
    is_internal: bool = True


class Suggestions(BaseModel):
    suggestions: list[AutocompleteSuggestion]


class AffiliationPeriod(BaseModel):
    """One affiliation period for the profile card ('from'/'to' are date strings)."""

    name: str
    start: str | None = None
    end: str | None = None
    current: bool = False
    is_uu: bool = False


class PersonInfo(BaseModel):
    author_id: str
    name: str
    departments: list[str]
    # True when the person was found in Pure — the frontend uses this to show
    # "Utrecht University" / "Universiteit Utrecht" rather than a graph-derived org name.
    is_uu: bool = False
    # Confirmed affiliation for non-UU persons, sourced from OpenAlex enrichment.
    organization: str | None = None
    orcid: str | None = None
    openalex_id: str | None = None
    # OpenAlex display name when it differs from the canonical Pure name
    # ("X. Lu" vs "Xixi Lu") — enrichment, shown as "also known as".
    name_variant: str | None = None
    n_outputs: int | None = None
    scopus_id: str | None = None
    isni: str | None = None
    # Per-period affiliation history, current first then most recently ended.
    affiliations: list[AffiliationPeriod] = []
