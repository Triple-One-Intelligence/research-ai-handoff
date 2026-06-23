# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Pipelines that list recent publications (newest first).

``RecentPublicationsPipeline`` can optionally filter by topic. ``RecentPublicationsByTopicPipeline``
is the same flow, but uses the topic-specific prompt for the dedicated API route.
"""

from __future__ import annotations

import asyncio

from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState, RetrievalStrategy
from app.pipelines.constants import RANKED_LIST_CONTEXT_MAX_ROWS
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.evidence_sources import (
    source_dict_rows_from_publications_with_abstract,
    source_dict_rows_from_vector_hits,
)
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    DeduplicatePublicationsByNormalizedTitle,
    FetchAbstractsByDoi,
    FetchAuthorsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
    enrich_similar_publications_with_authors,
    fetch_publications_year_desc_for_request,
)
from app.pipelines.steps.c_retrieval import (
    DecideRetrievalStrategy,
    PublicationsToEvidenceBlocks,
    VectorRetrievePublications,
)
from app.pipelines.steps.d_budget import (
    BuildNumberedDocumentBlocks,
    ComputeDataBudget,
    FitPublicationsToBudget,
)
from app.pipelines.steps.e_prompt import (
    AnnotateListPipelineInstructions,
    AppendTopicClauseToInstruction,
    BuildPipelineUserPrompt,
)
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest

class _RecentPublicationsBase(BasePipeline):
    """Shared scaffolding for the two recent-publications variants.

    The two variants only differ in whether topic-mode is taken (C1's recent
    branch). Pulling the shared step graph into one base avoids divergent
    construction code in the two subclasses.
    """

    kind: ClassVar[PipelineKind] = "synthesis"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Publication chain: fetch from Neo4j, normalise, dedupe titles, attach abstracts.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.dedup_titles = DeduplicatePublicationsByNormalizedTitle()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.fetch_authors = FetchAuthorsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()
        # Evidence + budget + final message assembly.
        self.evidence_blocks = PublicationsToEvidenceBlocks()
        self.compute_budget = ComputeDataBudget()
        self.fit_publications = FitPublicationsToBudget()
        self.numbered_blocks = BuildNumberedDocumentBlocks()
        self.annotate_list = AnnotateListPipelineInstructions()
        self.append_topic_clause = AppendTopicClauseToInstruction()
        self.build_prompt = BuildPipelineUserPrompt()
        # Topic branch needs an extra decision + vector search.
        self.decide_strategy = DecideRetrievalStrategy()
        self.vector_retrieve = VectorRetrievePublications(ai)

    async def _graph_evidence(self, req: PipelineRequest):
        # A1 → A2 → A6 → A3 → A4 → A5 keeps the legacy code path intact.
        publications = await fetch_publications_year_desc_for_request(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            req=req,
            limit=RANKED_LIST_CONTEXT_MAX_ROWS,
        )
        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            dedupe_step=self.dedup_titles,
            fetch_authors=self.fetch_authors,
        )
        source_dicts = source_dict_rows_from_publications_with_abstract(items)
        return items, source_dicts

    async def _canonical_topic_evidence(self, req: PipelineRequest, topic: str):
        # Canonical :Topic edge first (product decision): an exact OpenAlex topic
        # name match retrieves via HAS_TOPIC — deterministic and complete for
        # on-taxonomy subjects. Off-taxonomy subjects return [] and fall through
        # to vector retrieval.
        rows = await asyncio.to_thread(
            self.connections.get_recent_outputs_by_canonical_topic,
            req.entity.id,
            entity_type=req.entity.type,
            topic=topic,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            limit=RANKED_LIST_CONTEXT_MAX_ROWS,
        )
        if not rows:
            return [], []
        publications = await self.format_publications.run(rows)
        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            dedupe_step=self.dedup_titles,
            fetch_authors=self.fetch_authors,
        )
        source_dicts = source_dict_rows_from_publications_with_abstract(items)
        return items, source_dicts

    async def _vector_evidence(self, req: PipelineRequest, topic: str):
        # Vector retrieval returns publications ordered by SIMILARITY score, but
        # this pipeline's prompt asks for "most recent first". Re-sort the
        # similarity-selected set by year DESC so the Document [N] blocks the
        # LLM sees are already chronologically ordered. This guarantees the
        # rendered list is genuinely newest-first regardless of LLM ordering
        # behaviour, and keeps `state.sources` aligned with the prompt.
        similar = await self.vector_retrieve.run(
            query=topic,
            entity=req.entity,
            language=req.language,
            top_k=RANKED_LIST_CONTEXT_MAX_ROWS,
            hyde_text=None,  # Topic string IS the embedding query — no HyDE here.
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
        )
        # Sort key tuple `(has_year, year)` keeps publications with a known year
        # ahead of those without when reverse=True, then orders the known years
        # newest-first. None values cannot be compared directly so we project
        # them to (False, 0) which sorts last.
        ordered = sorted(
            similar,
            key=lambda item: (item.year is not None, item.year or 0),
            reverse=True,
        )
        ordered = await enrich_similar_publications_with_authors(
            items=list(ordered),
            fetch_authors=self.fetch_authors,
        )
        source_dicts = source_dict_rows_from_vector_hits(ordered)
        return ordered, source_dicts

    async def _assemble_prompt(
        self,
        req: PipelineRequest,
        state: PipelineRunState,
        evidence_items,
        source_dicts,
        topic: str | None,
        topic_vector_empty: bool,
    ) -> str:
        # C4 → D1 → D3 → D4. Recent uses the total budget (no graph reservation).
        evidence_tuples = await self.evidence_blocks.run(evidence_items)
        instruction = PIPELINE_PROMPTS[self.name]
        if topic:
            # E2 query-mode: focus the LLM on the topic explicitly.
            instruction = await self.append_topic_clause.run(
                base_instruction=instruction, topic=topic, mode="query"
            )
        budget = await self.compute_budget.run(
            entity=req.entity, pipeline_instruction=instruction
        )
        fit_result = await self.fit_publications.run(
            evidence=evidence_tuples, budget_tokens=budget
        )
        fitted = fit_result.blocks
        state.debug["data_budget_tokens"] = budget
        state.debug["pubs_stripped_from_budget"] = fit_result.pubs_stripped_from_budget
        if not fitted:
            return await self.build_prompt.run(
                entity=req.entity,
                pipeline_instruction=instruction,
                language=req.language,
                sections=[LABELS.fallback_no_publications],
            )
        documents_block = await self.numbered_blocks.run(fitted)
        # E3: count + optional "no match" instruction.
        annotations = await self.annotate_list.run(
            fitted_document_count=len(fitted),
            topic=topic,
            topic_vector_empty=topic_vector_empty,
        )
        # Slice the sources to the number of evidence blocks that survived budget.
        state.sources = source_dicts[: len(fitted)]
        # Layout: count_note BEFORE the doc blocks, no_match_note AFTER (matches
        # the legacy `[count_note, _pub_blocks(fitted), no_match_note]` order).
        sections = [annotations[0] if annotations else "", documents_block]
        if len(annotations) > 1:
            sections.append(annotations[1])
        return await self.build_prompt.run(
            entity=req.entity,
            pipeline_instruction=instruction,
            language=req.language,
            sections=sections,
        )


class RecentPublicationsPipeline(_RecentPublicationsBase):
    """Chronologically ordered recent publications (no topic).

    Uses A1 → A2 → A6 → A3 → A4 → A5 → C4 → D1 → D3 → D4 → E3 → E1 → F-stack.
    """

    name: ClassVar[PipelineName] = PipelineName.recentPublications

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        topic = (req.topic or "").strip()
        # C1 here is informational only — retrieval path is selected by topic presence.
        strategy = await self.decide_strategy.run(
            pipeline_mode="recent",
            publication_count=0,
            graph_first_threshold=0,
            topic=topic or None,
            vector_has_hits=True if topic else None,
        )
        state.debug["retrieval_strategy"] = str(strategy)
        state.debug["hyde_used"] = False
        if topic:
            canonical_items, canonical_sources = await self._canonical_topic_evidence(req, topic)
            if canonical_items:
                state.debug["retrieval_strategy"] = "canonical_topic"
                return await self._assemble_prompt(
                    req,
                    state,
                    canonical_items,
                    canonical_sources,
                    topic=topic,
                    topic_vector_empty=False,
                )
            vector_items, vector_sources = await self._vector_evidence(req, topic)
            if vector_items:
                state.debug["retrieval_strategy"] = str(RetrievalStrategy.vector_topic)
                return await self._assemble_prompt(
                    req,
                    state,
                    vector_items,
                    vector_sources,
                    topic=topic,
                    topic_vector_empty=False,
                )
            state.debug["retrieval_strategy"] = str(RetrievalStrategy.vector_topic_fallback_graph)
            items, source_dicts = await self._graph_evidence(req)
            return await self._assemble_prompt(
                req, state, items, source_dicts, topic=topic, topic_vector_empty=True
            )
        items, source_dicts = await self._graph_evidence(req)
        return await self._assemble_prompt(
            req, state, items, source_dicts, topic=None, topic_vector_empty=False
        )


class RecentPublicationsByTopicPipeline(RecentPublicationsPipeline):
    """Same retrieval as ``RecentPublicationsPipeline``; uses the by-topic prompt entry."""

    name: ClassVar[PipelineName] = PipelineName.recentPublicationsByTopic

