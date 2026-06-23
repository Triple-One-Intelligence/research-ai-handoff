# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared ``BaseModel`` types for step inputs and outputs.

Each model matches one step's documented input/output in
``docs/pipeline-stappen-en-pipelines.md``. Keeping them here avoids import cycles
between steps, repositories, and the AI service.
"""

from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.entities import Publication

# Allow Pydantic models to hold arbitrary dict payloads (graph rows are loosely typed).
_LooseConfig = ConfigDict(arbitrary_types_allowed=True)


# --- Publication-side data ---------------------------------------------------


class PublicationWithAbstract(BaseModel):
    """Pairs a Publication with its resolved abstract text (A5 output).

    `resolved_abstract` is the empty string when no abstract was found anywhere
    in the publication's representative or version DOIs. C4 keeps the empty
    string so it can emit an empty trailing `Abstract:` slot rather than
    silently dropping the abstract field.
    """

    model_config = _LooseConfig

    publication: Publication
    resolved_abstract: str = ""


class EvidenceTuple(BaseModel):
    """One `(core_text, abstract_text)` block ready for D3's budget fitter."""

    core_text: str
    abstract_text: str = ""

    def as_tuple(self) -> tuple[str, str]:
        """Return the same shape as the legacy `_pub_entry` tuple result."""
        return (self.core_text, self.abstract_text)


# --- Graph context (B-series) ------------------------------------------------


class PersonGraphContext(BaseModel):
    """Composed result of B1a (affiliations) + B1b (top collaborators) + profile."""

    model_config = _LooseConfig

    affiliations_rows: list[dict[str, Any]] = Field(default_factory=list)
    collaborators_rows: list[dict[str, Any]] = Field(default_factory=list)
    # Enriched profile (departments / affiliation / ORCID presence) from B1's profile fetch.
    # Empty dict when the person is not yet enriched, so rendering degrades gracefully.
    profile: dict[str, Any] = Field(default_factory=dict)


class OrganizationGraphContext(BaseModel):
    """Composed result of B2a (members) + B2b (related organizations)."""

    model_config = _LooseConfig

    members_rows: list[dict[str, Any]] = Field(default_factory=list)
    related_orgs_rows: list[dict[str, Any]] = Field(default_factory=list)


# --- Vector retrieval (C3) ---------------------------------------------------


class SimilarPublication(BaseModel):
    """One row of vector-similar publication output (C3 / AIService)."""

    doi: str
    title: str | None = None
    year: int | None = None
    category: str | None = None
    venue: str | None = None
    abstract: str | None = None
    # False marks weak_embedding (title-only) hits so prompts can say
    # "no abstract available" honestly instead of implying full-text grounding.
    has_abstract: bool = False
    authors: list[str] = Field(default_factory=list)
    score: float | None = None
    # Hybrid retrieval provenance: "vector", "fulltext", or "both". Fulltext-only
    # rows have score=None (no cosine) and carry the Lucene score separately.
    match_type: str | None = None
    lexical_score: float | None = None


# --- Ranked lists (D5-D10) ---------------------------------------------------


class RankedRow(BaseModel):
    """One entry in a ranked list (collaborator, organisation, member, …)."""

    model_config = _LooseConfig

    display_name: str
    count: int
    metric_label: str = "shared publications"


# --- Topic-mining (G-series) -------------------------------------------------


# Mode used by G1 to choose between vector, rules, or LLM-batched filtering.
SubjectFilterMethod = Literal["vector", "rules", "llm_batch"]

# Scope keyword used by G2; lifted directly from the doc's product-defined names.
# Not directly used now because of the removal of some prompts, but kept for future use.
ExternalScope = Literal["outside_own_org", "outside_own_department", "non_university"]

# Whether G3 aggregates over persons or organisations.
PartnerDimension = Literal["person", "organization"]


class EvidencePack(BaseModel):
    """Output of G4 — selected evidence text rendered as ready-to-use lines.
    Depends on the threshold for the number of publications to include abstracts or not"""

    mode: Literal["titles_only", "titles_and_abstracts"]
    lines: list[str]


class ThemeDistributionEntry(BaseModel):
    """One row in G6's `distribution` dict.
    
    Not used in current implementation, but kept for future use.
    """

    count: int
    share: float


class ThemeDistribution(BaseModel):
    """Output of G6 — theme classification result.

    G6 is a stub today: while strategic-theme definitions are still being
    finalised, the production stub returns an empty `entries` map and reports
    every input publication under `unclassified_count`.

    Not used in current implementation, but kept for future use.
    """

    entries: dict[str, ThemeDistributionEntry] = Field(default_factory=dict)
    unclassified_count: int = 0
    summary_lines: list[str] = Field(default_factory=list)
