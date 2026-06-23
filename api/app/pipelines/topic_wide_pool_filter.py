# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared wide publication pool + G1 topic filter orchestration.

Several pipelines fetch ``TOPIC_FILTER_CANDIDATE_POOL`` publications from the graph,
then intersect with vector-filtered matches (G1). Callers differ in ``top_k`` and in
whether an empty G1 result should fall back to an unfiltered prefix for prompting.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.pipelines.steps.a_publications import (
    FetchPublicationsForEntity,
    FormatPublicationRows,
    fetch_publications_year_desc_for_request,
)
from app.pipelines.steps.g_topic import FilterPublicationsBySubject
from app.schemas.ai import PipelineRequest
from app.schemas.entities import Publication


@dataclass(frozen=True)
class TopicWidePoolFilterOutcome:
    """Result of loading a broad candidate pool and applying G1."""

    candidates: list[Publication]
    """All publications from A1+A2 up to ``pool_limit`` (year window from ``req``)."""
    g1_filtered: list[Publication]
    """Subset semantically matching ``topic``; may be empty."""
    scores: dict[str, float] | None
    """Per-DOI similarity scores when G1 used vector mode; otherwise ``None``."""
    evidence_publications: list[Publication]
    """Publications downstream steps should attach abstracts to / rank.

    Normally equals ``g1_filtered``. When G1 is empty and ``empty_evidence_fallback_head``
    was set, this is ``candidates[:head]`` so prompts stay grounded.
    """
    used_empty_pool_fallback: bool
    """True when ``g1_filtered`` was empty and evidence uses the unfiltered prefix."""


async def load_wide_pool_and_filter_by_subject(
    *,
    fetch_step: FetchPublicationsForEntity,
    format_step: FormatPublicationRows,
    filter_step: FilterPublicationsBySubject,
    req: PipelineRequest,
    topic: str,
    pool_limit: int,
    g1_top_k: int,
    empty_evidence_fallback_head: int | None = None,
) -> TopicWidePoolFilterOutcome:
    """Run A1+A2 with ``pool_limit``, then G1 vector filter with explicit ``top_k``.

    Parameters
    ----------
    empty_evidence_fallback_head:
        When G1 returns no publications, if this is an ``int``, ``evidence_publications``
        becomes ``candidates[:head]`` and ``used_empty_pool_fallback`` is ``True``.
        If ``None``, ``evidence_publications`` is empty when G1 is empty.
    """

    candidates = await fetch_publications_year_desc_for_request(
        fetch_step=fetch_step,
        format_step=format_step,
        req=req,
        limit=pool_limit,
    )
    filter_result = await filter_step.run(
        publications=candidates,
        subject=topic,
        entity=req.entity,
        language=req.language,
        method="vector",
        top_k=g1_top_k,
        year_from=req.publication_year_from,
        year_to=req.publication_year_to,
    )
    g1_filtered = filter_result.filtered_publications
    scores = filter_result.scores

    if g1_filtered:
        return TopicWidePoolFilterOutcome(
            candidates=candidates,
            g1_filtered=g1_filtered,
            scores=scores,
            evidence_publications=g1_filtered,
            used_empty_pool_fallback=False,
        )

    if empty_evidence_fallback_head is not None:
        head_n = max(empty_evidence_fallback_head, 0)
        fallback_pool = candidates[:head_n] if head_n else []
        return TopicWidePoolFilterOutcome(
            candidates=candidates,
            g1_filtered=g1_filtered,
            scores=scores,
            evidence_publications=fallback_pool,
            used_empty_pool_fallback=bool(fallback_pool),
        )

    return TopicWidePoolFilterOutcome(
        candidates=candidates,
        g1_filtered=g1_filtered,
        scores=scores,
        evidence_publications=[],
        used_empty_pool_fallback=False,
    )
