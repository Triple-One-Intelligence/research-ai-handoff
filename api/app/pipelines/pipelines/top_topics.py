# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Top research topics pipeline (top 5).

Section 2 "Top onderzoeksonderwerpen (top 5)": the new database carries canonical
OpenAlex HAS_TOPIC edges, so the ranking is a deterministic graph aggregation —
the T1/T2 LLM mining passes are gone. The publication pool is still fetched so
ranked lines can cite numbered Document evidence, and the final LLM pass only
writes the one-line descriptions.
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import PUBLICATION_POOL_LIMIT, TITLES_ONLY_PROMPT_THRESHOLD
from app.pipelines.evidence_sources import source_dict_rows_from_publications_with_abstract
from app.pipelines.graph_topics import TOP_TOPICS_LIMIT, graph_ranked_research_topics
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.ranked_prompt_helpers import finalize_ranked_list_user_prompt
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    FetchAbstractsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
    fetch_publications_year_desc_for_request,
)
from app.pipelines.steps.d_budget import (
    ComputeDataBudget,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
)
from app.pipelines.steps.e_prompt import BuildPipelineUserPrompt
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest


class TopResearchTopicsPipeline(BasePipeline):
    """Identify the top 5 research topics via canonical HAS_TOPIC aggregation."""

    name: ClassVar[PipelineName] = PipelineName.topResearchTopics
    kind: ClassVar[PipelineKind] = "ranked_list"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Publication pull + abstracts feed the numbered evidence documents the
        # ranked topic lines cite; the topic ranking itself comes from the graph.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()
        self.compute_budget = ComputeDataBudget()
        self.fit_ranked = FitRankedLinesToBudget()
        self.wrap_section = WrapRankedSectionWithHeader()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        instruction = PIPELINE_PROMPTS[self.name]
        publications = await fetch_publications_year_desc_for_request(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            req=req,
            limit=PUBLICATION_POOL_LIMIT,
        )

        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            titles_only_when_over=TITLES_ONLY_PROMPT_THRESHOLD,
        )

        ranked_lines, topic_debug, _topic_rows = await graph_ranked_research_topics(
            connections=self.connections,
            entity_id=req.entity.id,
            entity_type=req.entity.type,
            items=items,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            limit=TOP_TOPICS_LIMIT,
            include_publication_count_in_lines=False,
        )

        evidence_mode = (
            "titles_only"
            if len(items) > TITLES_ONLY_PROMPT_THRESHOLD
            else "titles_and_abstracts"
        )
        state.debug["retrieval_strategy"] = "graph_topic_aggregation"
        state.debug["evidence_mode"] = evidence_mode
        state.debug["topic_pool_count"] = len(items)
        state.debug.update(topic_debug)
        # Sources align with the ranked-line citation indices (pool, year_desc order).
        state.sources = source_dict_rows_from_publications_with_abstract(items)

        return await finalize_ranked_list_user_prompt(
            req=req,
            state=state,
            instruction=instruction,
            lines=ranked_lines,
            section_label=LABELS.section_research_topics_ranked,
            fallback_when_empty=LABELS.fallback_no_research_topics,
            compute_budget=self.compute_budget,
            fit_ranked=self.fit_ranked,
            wrap_section=self.wrap_section,
            build_prompt=self.build_prompt,
            retrieval_strategy="graph_topic_aggregation",
        )
