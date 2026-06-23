# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Turn retrieved papers into dict rows for ``state.sources`` (shown in the sources panel)."""

from __future__ import annotations

from collections.abc import Sequence

from app.pipelines.models import PublicationWithAbstract, SimilarPublication


def source_dict_rows_from_publications_with_abstract(
    items: Sequence[PublicationWithAbstract],
) -> list[dict]:
    """Build one structured row per publication evidence item for the sources panel."""

    rows: list[dict] = []
    for item in items:
        rows.append(
            {
                "doi": item.publication.doi,
                "title": item.publication.title,
                "year": item.publication.year,
                "category": item.publication.category,
                "abstract_present": bool(item.resolved_abstract),
            }
        )
    return rows


def source_dict_rows_from_vector_hits(items: Sequence[SimilarPublication]) -> list[dict]:
    """Build structured rows for ``sources`` from C3 vector retrieval hits (scores preserved)."""

    rows: list[dict] = []
    for item in items:
        rows.append(
            {
                "doi": item.doi,
                "title": item.title,
                "year": item.year,
                "category": item.category,
                "abstract_present": bool(item.abstract),
                "score": item.score,
            }
        )
    return rows
