# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Graph-derived research topics (replaces T1/T2 LLM topic mining).

The new database carries canonical OpenAlex ``HAS_TOPIC`` edges (98.5% coverage),
so "what does this person/org work on" is a deterministic aggregation instead of
an LLM extraction pass. This module mirrors the ``mine_ranked_research_topics``
return contract — ``(ranked_lines, debug, TopicRankRow list)`` — so the ranked-list
and synthesis pipelines swap over without changing their citation handling. The
LLM's only remaining job is writing the one-line descriptions in the final answer.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from app.pipelines.models import PublicationWithAbstract
from app.repositories.connections import ConnectionsRepository
from app.utils.topic_mining import (
    TopicRankRow,
    format_topic_ranked_lines,
    wrap_precomputed_research_areas_section,
)

# Topic rows fetched per entity: top_topics shows five, layman/CV evidence
# selection benefits from a slightly wider net before citation filtering.
TOP_TOPICS_LIMIT = 5
EVIDENCE_TOPICS_LIMIT = 8

# Strongest-scoring outputs carried per topic for citation mapping.
DOIS_PER_TOPIC = 8

# Example titles shown inline per ranked topic line.
EXAMPLE_TITLES_PER_TOPIC = 2

# OpenAlex topics are enrichment, not the truth backbone (Pure is): Pure-only
# outputs carry no HAS_TOPIC edges, so the counts can under-represent part of the
# record. The note rides along with the ranked lines so the LLM presents the
# ranking as indicative rather than exhaustive.
TOPIC_PROVENANCE_NOTE = (
    "(Provenance: topic ranking derived from the OpenAlex topic classification — "
    "enrichment data, not the authoritative Pure record. Publications without "
    "OpenAlex coverage are not counted; treat the ranking as indicative.)"
)


def _doc_index_by_key(items: list[PublicationWithAbstract]) -> dict[str, int]:
    """Map publication DOI/id to its 1-based Document [N] index in the evidence pool."""
    return {
        item.publication.doi: index
        for index, item in enumerate(items, start=1)
        if item.publication.doi
    }


def _rows_from_topic_records(
    records: list[dict[str, Any]],
    items: list[PublicationWithAbstract],
) -> list[TopicRankRow]:
    index_by_key = _doc_index_by_key(items)
    rows: list[TopicRankRow] = []
    for record in records:
        name = record.get("topic")
        if not name:
            continue
        doc_indices = [
            index_by_key[doi]
            for doi in record.get("dois") or []
            if doi in index_by_key
        ]
        example_titles = []
        for doc_index in doc_indices[:EXAMPLE_TITLES_PER_TOPIC]:
            title = items[doc_index - 1].publication.title
            if title and title.strip():
                example_titles.append(title.strip())
        rows.append(
            TopicRankRow(
                canonical_name=str(name),
                publication_count=int(record.get("n_outputs") or 0),
                supporting_doc_indices=doc_indices,
                example_titles=example_titles,
            )
        )
    return rows


async def graph_ranked_research_topics(
    *,
    connections: ConnectionsRepository,
    entity_id: str,
    entity_type: Literal["person", "organization"],
    items: list[PublicationWithAbstract],
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = TOP_TOPICS_LIMIT,
    include_publication_count_in_lines: bool = True,
) -> tuple[list[str], dict[str, Any], list[TopicRankRow]]:
    """Return ranked topic lines, debug counters, and rank rows from HAS_TOPIC edges.

    Topic display uses the OpenAlex taxonomy names verbatim (product decision
    2026-06-10). Citation indices point into ``items`` (the year_desc evidence
    pool); topics whose supporting outputs fall outside the pool keep an empty
    citation list rather than being dropped — the count is still career-truthful.
    """
    records = await asyncio.to_thread(
        connections.get_entity_top_topics,
        entity_id,
        entity_type=entity_type,
        year_from=year_from,
        year_to=year_to,
        limit=limit,
        dois_per_topic=DOIS_PER_TOPIC,
    )
    rows = _rows_from_topic_records(records, items)
    lines = format_topic_ranked_lines(
        rows, include_publication_count=include_publication_count_in_lines
    )
    if lines:
        lines = [*lines, TOPIC_PROVENANCE_NOTE]
    debug: dict[str, Any] = {
        "topic_source": "graph_has_topic",
        "topic_extraction_doc_count": len(items),
        "topic_canonical_count": len(rows),
        "topic_rows_with_citations": sum(1 for r in rows if r.supporting_doc_indices),
    }
    return lines, debug, rows


async def graph_precomputed_research_areas_section(
    *,
    connections: ConnectionsRepository,
    entity_id: str,
    entity_type: Literal["person", "organization"],
    items: list[PublicationWithAbstract],
    year_from: int | None = None,
    year_to: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Wrapped research-areas context block for layman/CV synthesis prompts."""
    lines, debug, _rows = await graph_ranked_research_topics(
        connections=connections,
        entity_id=entity_id,
        entity_type=entity_type,
        items=items,
        year_from=year_from,
        year_to=year_to,
        limit=TOP_TOPICS_LIMIT,
        include_publication_count_in_lines=False,
    )
    return wrap_precomputed_research_areas_section(lines), debug
