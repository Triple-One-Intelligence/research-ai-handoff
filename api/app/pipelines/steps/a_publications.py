# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""A-series steps (A1–A6): load publications from the graph and clean them up."""

from __future__ import annotations

import asyncio
from typing import Any

from app.pipelines.base import PipelineStep, SyncPipelineStep
from app.pipelines.models import PublicationWithAbstract, SimilarPublication
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository
from app.schemas.ai import EntityRef, PipelineRequest
from app.schemas.connections import (
    PUBLICATION_YEAR_DEDUP_FALLBACK,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
    PublicationsSort,
)
from app.schemas.entities import Publication
from app.utils.formatters import authors_by_doi_from_author_root_rows, format_publications


# Legacy-harvested publication records occasionally have `pub.abstract` filled with
# the title text when the upstream source system (Pure, Zenodo, etc.) had no real
# abstract. Treating those as missing prevents "Abstract: <title>" duplication in
# the prompt — that line carries no extra signal and just inflates tokens / can
# mislead the LLM into thinking abstract content exists.
def strip_title_as_abstract(abstract: str | None, title: str | None) -> str:
    """Return an empty string when `abstract` is just the title duplicated.

    The comparison is case-insensitive and whitespace-trimmed so cosmetic
    differences (trailing newline, leading capital) do not let a title-as-abstract
    value slip through. A genuinely empty abstract or missing title also resolves
    to "" so callers can treat the result as the canonical "no abstract" sentinel.
    """
    # Normalise both sides up-front so the equality check only inspects the textual
    # content, not surrounding whitespace or casing differences.
    abstract_text = (abstract or "").strip()
    if not abstract_text:
        return ""
    title_text = (title or "").strip()
    if title_text and abstract_text.lower() == title_text.lower():
        return ""
    # Preserve the original abstract (untrimmed) so downstream consumers keep the
    # exact text that came from the data source.
    return abstract or ""


class FetchPublicationsForEntity(PipelineStep):
    """A1 — fetchPublicationsForEntity.

    Reads raw publication rows from Neo4j for a person or organisation, with
    sort/limit/year-window/cursor parameters mirroring the right-panel filter
    on the frontend. Returns the rows untouched — normalisation happens in A2.
    """

    code = "A1"
    name = "fetchPublicationsForEntity"

    def __init__(self, connections: ConnectionsRepository):
        # Stored as a public attribute so unit tests can swap the repo without
        # patching the constructor.
        self.connections = connections

    async def run(
        self,
        *,
        entity: EntityRef,
        sort: PublicationsSort = "year_desc",
        limit: int,
        year_from: int | None = None,
        year_to: int | None = None,
        exclude_categories: tuple[str, ...] = (),
        dedup_year_fallback: int = PUBLICATION_YEAR_DEDUP_FALLBACK,
        year_fallback: int = PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
        cursor_has_year: str | None = None,
        cursor_year: str | None = None,
        cursor_key: str | None = None,
        cursor_doi: str | None = None,
        title_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return raw publication rows from the graph for the given entity."""
        # Selects person- vs org-scoped query at runtime; both have identical
        # parameter shapes so a single kwargs dict drives either.
        method = (
            self.connections.get_person_publications
            if entity.type == "person"
            else self.connections.get_org_publications
        )
        kwargs = dict(
            sort=sort,
            limit=limit,
            exclude_categories=exclude_categories,
            dedup_year_fallback=dedup_year_fallback,
            year_fallback=year_fallback,
            year_from=year_from,
            year_to=year_to,
            cursor_has_year=cursor_has_year,
            cursor_year=cursor_year,
            cursor_key=cursor_key,
            cursor_doi=cursor_doi,
            title_filter=title_filter,
        )
        # The driver is synchronous; offload to a thread so the event loop is
        # free to interleave other awaitable steps (graph context, HyDE, …).
        return await asyncio.to_thread(method, entity.id, **kwargs)


class FormatPublicationRows(SyncPipelineStep):
    """A2 — formatPublicationRows.

    Wraps `app.utils.formatters.format_publications`, which already produces
    the canonical Pydantic Publication shape (DOI, title, year, category,
    versions). Kept as a thin step class so it can be substituted in tests
    (e.g. to assert call order) without monkey-patching the util module.
    """

    code = "A2"
    name = "formatPublicationRows"

    def _run(self, rows: list[dict[str, Any]]) -> list[Publication]:
        return format_publications(rows)


async def fetch_publications_year_desc_for_request(
    *,
    fetch_step: FetchPublicationsForEntity,
    format_step: FormatPublicationRows,
    req: PipelineRequest,
    limit: int,
    exclude_categories: tuple[str, ...] = (),
) -> list[Publication]:
    """Compose A1+A2 using the caller's year window and newest-first ordering.

    Keeps Neo4j parameters identical to inline ``fetch_publications.run`` + ``format_publications.run``.
    """

    raw = await fetch_step.run(
        entity=req.entity,
        sort="year_desc",
        limit=limit,
        year_from=req.publication_year_from,
        year_to=req.publication_year_to,
        exclude_categories=exclude_categories,
    )
    return await format_step.run(raw)


class CollectDoiUniverse(SyncPipelineStep):
    """A3 — collectDoiUniverse.

    Builds the de-duplicated set of DOIs to query A4 with: the representative
    DOI of each publication plus every version DOI present. Uniqueness is
    enforced via a `set` lookup so callers don't have to dedupe themselves;
    order is otherwise stable for tests (representative DOIs first, then
    versions in iteration order).
    """

    code = "A3"
    name = "collectDoiUniverse"

    def _run(self, publications: list[Publication]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for pub in publications:
            # Representative DOI: each Publication always carries one.
            if pub.doi and pub.doi not in seen:
                seen.add(pub.doi)
                result.append(pub.doi)
            for version in pub.versions or []:
                vdoi = version.get("doi")
                if isinstance(vdoi, str) and vdoi and vdoi not in seen:
                    seen.add(vdoi)
                    result.append(vdoi)
        return result


def resolve_authors_for_publication(
    pub: Publication, authors_by_doi: dict[str, list[str]]
) -> list[str]:
    """Return author names for a publication, preferring its representative DOI."""
    if pub.doi in authors_by_doi and authors_by_doi[pub.doi]:
        return authors_by_doi[pub.doi]
    for version in pub.versions or []:
        vdoi = version.get("doi")
        if isinstance(vdoi, str) and authors_by_doi.get(vdoi):
            return authors_by_doi[vdoi]
    return []


def apply_authors_to_publication_with_abstract_items(
    items: list[PublicationWithAbstract],
    authors_by_doi: dict[str, list[str]],
) -> list[PublicationWithAbstract]:
    """Attach resolved author lists onto each evidence item's ``Publication``."""
    result: list[PublicationWithAbstract] = []
    for item in items:
        authors = resolve_authors_for_publication(item.publication, authors_by_doi)
        result.append(
            PublicationWithAbstract(
                publication=item.publication.model_copy(update={"authors": authors}),
                resolved_abstract=item.resolved_abstract,
            )
        )
    return result


class FetchAuthorsByDoi(PipelineStep):
    """Batch-fetch author display names keyed by publication DOI (Neo4j person-roots)."""

    code = "A4b"
    name = "fetchAuthorsByDoi"

    def __init__(self, publications_repo: PublicationsRepository):
        self.publications_repo = publications_repo

    async def run(self, dois: list[str]) -> dict[str, list[str]]:
        if not dois:
            return {}
        rows = await asyncio.to_thread(
            self.publications_repo.find_author_roots_for_dois, dois
        )
        return authors_by_doi_from_author_root_rows(rows)


class FetchAbstractsByDoi(PipelineStep):
    """A4 — fetchAbstractsByDoi.

    Looks up abstracts in Neo4j keyed by DOI. Empty inputs short-circuit to
    an empty dict so callers do not pay a database round-trip on a no-op.
    """

    code = "A4"
    name = "fetchAbstractsByDoi"

    def __init__(self, publications_repo: PublicationsRepository):
        self.publications_repo = publications_repo

    async def run(self, dois: list[str]) -> dict[str, str]:
        if not dois:
            return {}
        # Neo4j driver is synchronous — keep the event loop free.
        return await asyncio.to_thread(self.publications_repo.find_abstracts_by_doi, dois)


class AttachAbstractsToPublications(SyncPipelineStep):
    """A5 — attachAbstractsToPublications.

    Pairs each `Publication` with the best abstract found across its
    representative DOI and any version DOIs. The representative DOI always
    wins: if the representative has an abstract we never look at versions,
    so behaviour matches the legacy `_find_abstract` helper exactly.
    """

    code = "A5"
    name = "attachAbstractsToPublications"

    def _run(
        self,
        publications: list[Publication],
        abstracts_by_doi: dict[str, str],
    ) -> list[PublicationWithAbstract]:
        result: list[PublicationWithAbstract] = []
        for pub in publications:
            result.append(
                PublicationWithAbstract(
                    publication=pub,
                    resolved_abstract=self._resolve_one(pub, abstracts_by_doi),
                )
            )
        return result

    @staticmethod
    def _resolve_one(pub: Publication, abstracts: dict[str, str]) -> str:
        """Pick the abstract for one publication, preferring the representative DOI."""
        # The representative DOI is always inspected first so a populated entry
        # short-circuits before any version lookup runs.
        if pub.doi in abstracts:
            return strip_title_as_abstract(abstracts[pub.doi], pub.title)
        for version in pub.versions or []:
            vdoi = version.get("doi")
            if isinstance(vdoi, str) and vdoi in abstracts:
                # Version DOIs share the representative title — same filter applies
                # so a title-as-abstract on a preprint variant is also dropped.
                return strip_title_as_abstract(abstracts[vdoi], pub.title)
        return ""


class DeduplicatePublicationsByNormalizedTitle(SyncPipelineStep):
    """A6 — deduplicatePublicationsByNormalizedTitle.

    Drops near-duplicate entries that share the same (trimmed, lowercased)
    title, keeping the first occurrence (which under year_desc sort is the
    newest). Items with no title pass through unchanged because there is no
    safe way to compare them.
    """

    code = "A6"
    name = "deduplicatePublicationsByNormalizedTitle"

    def _run(self, publications: list[Publication]) -> list[Publication]:
        seen_titles: set[str] = set()
        result: list[Publication] = []
        for pub in publications:
            key = (pub.title or "").strip().lower()
            # Empty title: cannot deduplicate, but the entry is still kept so the
            # downstream evidence list is not silently shrunk on bad metadata.
            if not key:
                result.append(pub)
                continue
            if key in seen_titles:
                continue
            seen_titles.add(key)
            result.append(pub)
        return result


async def attach_abstracts_for_evidence_bundle(
    *,
    publications: list[Publication],
    collect_dois: CollectDoiUniverse,
    fetch_abstracts: FetchAbstractsByDoi,
    attach_abstracts: AttachAbstractsToPublications,
    dedupe_step: DeduplicatePublicationsByNormalizedTitle | None = None,
    titles_only_when_over: int | None = None,
    fetch_authors: FetchAuthorsByDoi | None = None,
) -> list[PublicationWithAbstract]:
    """Run A6 (optional), then A3→A4→A5 or titles-only A5.

    ``dedupe_step`` runs first when provided (recent-publications chronology).
    When ``titles_only_when_over`` is ``None``, abstracts are always fetched.
    When set to *n*, publications lists longer than *n* skip A4 and attach empty
    abstract maps (topic-mining / wide-career style).
    """

    pubs = publications
    if dedupe_step is not None:
        pubs = await dedupe_step.run(pubs)

    if titles_only_when_over is None or len(pubs) <= titles_only_when_over:
        dois = await collect_dois.run(pubs)
        abstracts = await fetch_abstracts.run(dois) if dois else {}
        items = await attach_abstracts.run(pubs, abstracts)
    else:
        items = await attach_abstracts.run(pubs, {})

    if fetch_authors is not None and items:
        author_dois = await collect_dois.run([item.publication for item in items])
        authors_by_doi = await fetch_authors.run(author_dois) if author_dois else {}
        return apply_authors_to_publication_with_abstract_items(items, authors_by_doi)
    return items


async def enrich_similar_publications_with_authors(
    *,
    items: list[SimilarPublication],
    fetch_authors: FetchAuthorsByDoi,
) -> list[SimilarPublication]:
    """Attach Neo4j author lists onto vector-retrieved publications."""
    if not items:
        return items
    dois = [item.doi for item in items if item.doi]
    authors_by_doi = await fetch_authors.run(dois) if dois else {}
    return [
        item.model_copy(update={"authors": authors_by_doi.get(item.doi, [])})
        for item in items
    ]
