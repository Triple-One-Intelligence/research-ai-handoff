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


class Organization(BaseModel):
    organization_id: str
    name: str


class Publication(BaseModel):
    doi: str
    title: str | None = None
    year: int | None = None
    category: str | None = None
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


class AutocompleteSuggestion(BaseModel):
    id: str
    type: Literal["person", "organization"]
    name: str


class Suggestions(BaseModel):
    suggestions: list[AutocompleteSuggestion]
