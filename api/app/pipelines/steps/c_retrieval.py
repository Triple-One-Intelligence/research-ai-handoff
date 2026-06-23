# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""C-series steps (C1–C4): decide how to gather evidence, then turn publications into text blocks.

C1 picks a strategy (graph vs vector vs topic). C2 optionally asks the model for a
fake abstract (HyDE) to improve search. C3 runs vector search. C4 converts publication
rows into the ``(title block, abstract block)`` pairs the budget step expects.
"""

from __future__ import annotations

from app.pipelines.base import PipelineStep, RetrievalStrategy, SyncPipelineStep
from app.pipelines.constants import ABSTRACT_MAX_CHARS
from app.pipelines.models import EvidenceTuple, PublicationWithAbstract, SimilarPublication
from app.pipelines.steps.a_publications import strip_title_as_abstract
from app.schemas.ai import EntityRef
from app.services.ai import AIService


def truncate_abstract_for_hyde_context(abstract: str, *, max_chars: int = ABSTRACT_MAX_CHARS) -> str:
    """Trim a long abstract at a word boundary for HyDE grounding blocks."""
    if not abstract or len(abstract) <= max_chars:
        return abstract
    cut = abstract.rfind(" ", 0, max_chars)
    head = abstract[: cut if cut > 0 else max_chars].rstrip()
    return head + "\u2026"


def hyde_context_blocks_from_publications(
    items: list[PublicationWithAbstract],
    *,
    max_items: int,
) -> list[str]:
    """Format recent publications as HyDE grounding lines (title plus optional abstract)."""
    blocks: list[str] = []
    for item in items[:max_items]:
        title = (item.publication.title or "").strip()
        if not title:
            continue
        abstract = strip_title_as_abstract(item.resolved_abstract, title).strip()
        if abstract:
            abstract = truncate_abstract_for_hyde_context(abstract)
            blocks.append(f"- {title}\n  Abstract: {abstract}")
        else:
            blocks.append(f"- {title}")
    return blocks

class DecideRetrievalStrategy(SyncPipelineStep):
    """C1 — decideRetrievalStrategy.

    Encodes the table in `docs/pipeline-stappen-en-pipelines.md`. The
    `pipeline_mode` distinguishes between the summary-style branch (layman,
    NWO-CV, layman summary) and the recent-publications branch, which use
    different decision rules.
    """

    code = "C1"
    name = "decideRetrievalStrategy"

    def _run(
        self,
        *,
        pipeline_mode: str,
        publication_count: int,
        graph_first_threshold: int,
        topic: str | None,
        vector_has_hits: bool | None = None,
    ) -> RetrievalStrategy:
        """Pick the retrieval mode for the request.

        Parameters mirror the decision schema in section C1 of the design doc:
        - `pipeline_mode` is one of `"summary"` (layman / NWO CV)
          or `"recent"`; other values raise to surface mis-wiring early.
        - `publication_count` is the size of the entity's graph publication set.
        - `graph_first_threshold` is the cutoff (T) — equals the layman summary pool
          (see `LaymanSummaryPipeline` constants) so graph-first covers every fetched pub.
        - `topic` is the user-supplied topic, if any.
        - `vector_has_hits` is required when `pipeline_mode == "recent"` and a
          topic is set; True selects `vector_topic`, False selects the
          `vector_topic_fallback_graph` branch so the prompt never goes empty.
        """
        if pipeline_mode == "summary":
            return self._summary_strategy(publication_count, graph_first_threshold, topic)
        if pipeline_mode == "recent":
            return self._recent_strategy(topic, vector_has_hits)
        raise ValueError(f"Unknown pipeline_mode: {pipeline_mode!r}")

    @staticmethod
    def _summary_strategy(count: int, threshold: int, topic: str | None) -> RetrievalStrategy:
        # Small pub sets: graph-first is lossless. Topic is intentionally ignored
        # here — matches the historical summary-pipeline behaviour exactly.
        if count <= threshold:
            return RetrievalStrategy.graph_first
        # Larger sets need vector retrieval; HyDE seeds it with the recent titles
        # plus optionally the topic itself.
        return (
            RetrievalStrategy.vector_hyde_topic
            if topic
            else RetrievalStrategy.vector_hyde
        )

    @staticmethod
    def _recent_strategy(topic: str | None, vector_has_hits: bool | None) -> RetrievalStrategy:
        # No topic → straight graph ordered by year DESC.
        if not topic:
            return RetrievalStrategy.graph_recent
        # Topic supplied but the caller does not know yet — the pipeline will
        # have to call vector retrieval first and then re-decide; default to
        # vector_topic so the C3 step runs.
        if vector_has_hits is None or vector_has_hits:
            return RetrievalStrategy.vector_topic
        # Vector returned nothing: keep the prompt grounded in real publications
        # via the graph fallback to avoid hallucination.
        return RetrievalStrategy.vector_topic_fallback_graph


class GenerateHydeHypotheticalAbstract(PipelineStep):
    """C2 — generateHydeHypotheticalAbstract.

    Thin wrapper around `AIService.generate_hypothetical_document`. Kept as
    its own step so pipelines can swap in deterministic stubs in tests
    without monkey-patching the AI service.
    """

    code = "C2"
    name = "generateHydeHypotheticalAbstract"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        prompt: str,
        language: str,
        entity: EntityRef,
        context_titles: list[str] | None = None,
        context_publication_blocks: list[str] | None = None,
    ) -> str:
        return await self.ai.generate_hypothetical_document(
            prompt,
            language,
            entity,
            context_titles=context_titles,
            context_publication_blocks=context_publication_blocks,
        )


class VectorRetrievePublications(PipelineStep):
    """C3 — vectorRetrievePublications.

    Embedding-based similarity search over the entity's publication index.
    Thin wrapper around `AIService.get_similar_publications`: forwards the
    query, entity, language, `top_k`, optional HyDE text (from C2), and
    optional year bounds, then maps each raw service row to a typed
    `SimilarPublication` so pipelines and tests can rely on explicit fields
    (doi, title, year, category, abstract, score) instead of untyped dicts.
    C4 (`publicationsToEvidenceBlocks`) and the SSE sources builder consume
    this output directly.
    """

    code = "C3"
    name = "vectorRetrievePublications"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        query: str,
        entity: EntityRef,
        language: str,
        top_k: int,
        hyde_text: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[SimilarPublication]:
        rows = await self.ai.get_similar_publications(
            query,
            language,
            entity,
            top_k=top_k,
            hyde_text=hyde_text,
            year_from=year_from,
            year_to=year_to,
        )
        return [SimilarPublication(**row) for row in rows]


# A5 (`PublicationWithAbstract`) or C3 (`SimilarPublication`) rows fed into C4.
EvidencePublicationItem = PublicationWithAbstract | SimilarPublication


class PublicationsToEvidenceBlocks(SyncPipelineStep):
    """C4 — publicationsToEvidenceBlocks.

    Converts A5 output (`PublicationWithAbstract`) or C3 output (`SimilarPublication`)
    into the `(core_text, abstract_text)` tuples the budget fitter (D3) consumes.
    Abstracts longer than `ABSTRACT_MAX_CHARS` are truncated at a word boundary.
    """

    code = "C4"
    name = "publicationsToEvidenceBlocks"

    def _run(self, items: list[EvidencePublicationItem]) -> list[EvidenceTuple]:
        result: list[EvidenceTuple] = []
        for item in items:
            result.append(self._build_tuple(item))
        return result

    @classmethod
    def _build_tuple(cls, item: EvidencePublicationItem) -> EvidenceTuple:
        # Normalise A5/C3 input shapes into a single (doi, title, ...) view.
        doi, title, year, category, venue, abstract, authors = cls._extract_fields(item)
        abstract = cls._truncate_abstract(abstract)
        # Honesty over silence: when a publication has no abstract, say so in the
        # block instead of leaving the slot empty, so the LLM grounds claims in
        # titles only and can flag thin evidence (truthfulness-first decision).
        abstract_text = f"Abstract: {abstract}" if abstract else "Abstract: (no abstract available)"
        return EvidenceTuple(
            core_text=cls._build_core_text(doi, title, year, category, venue, authors),
            abstract_text=abstract_text,
        )

    @staticmethod
    def _extract_fields(
        item: EvidencePublicationItem,
    ) -> tuple[str, str | None, int | None, str | None, str | None, str, list[str]]:
        # PublicationWithAbstract path — internal A5 type. A5 already applied the
        # title-as-abstract filter when resolving, so the abstract here is trusted.
        if isinstance(item, PublicationWithAbstract):
            pub = item.publication
            return (
                pub.doi,
                pub.title,
                pub.year,
                pub.category,
                pub.venue,
                item.resolved_abstract or "",
                pub.authors or [],
            )
        # SimilarPublication path — internal C3 type. The vector index returns the
        # raw `pub.abstract` value, which can be a legacy title-as-abstract; strip
        # those here so the LLM never sees a duplicated "Abstract: <title>" block.
        return (
            item.doi,
            item.title,
            item.year,
            item.category,
            item.venue,
            strip_title_as_abstract(item.abstract, item.title),
            item.authors or [],
        )

    @staticmethod
    def _truncate_abstract(abstract: str) -> str:
        if not abstract or len(abstract) <= ABSTRACT_MAX_CHARS:
            return abstract
        # Cut at the nearest word boundary before the limit; if none exists in
        # range, hard-cut at the limit. Both branches add the trailing ellipsis.
        cut = abstract.rfind(" ", 0, ABSTRACT_MAX_CHARS)
        head = abstract[: cut if cut > 0 else ABSTRACT_MAX_CHARS].rstrip()
        return head + "\u2026"

    @staticmethod
    def _build_core_text(
        doi: str,
        title: str | None,
        year: int | None,
        category: str | None,
        venue: str | None = None,
        authors: list[str] | None = None,
    ) -> str:
        # Optional fields are omitted entirely when missing so the LLM never
        # sees "Title: None" placeholder noise.
        parts = [f"DOI: {doi}"]
        if title:
            parts.append(f"Title: {title}")
        if year:
            parts.append(f"Year: {year}")
        if category:
            parts.append(f"Category: {category}")
        if venue:
            parts.append(f"Venue: {venue}")
        if authors:
            parts.append(f"Authors: {'; '.join(authors)}")
        return "\n".join(parts)
