# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Output-matching-on-subject pipeline.

Section 2: "Output matchen op onderwerp (alle relevante output voor een
thema)". A1 → A2 → G1 (or C3+C4) → D1 → D3 → D4 → E2(query) → E1 → F-stack.
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import G1_DEFAULT_VECTOR_TOP_K, TOPIC_FILTER_CANDIDATE_POOL
from app.pipelines.topic_wide_pool_filter import load_wide_pool_and_filter_by_subject
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    FetchAbstractsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
)
from app.pipelines.steps.c_retrieval import PublicationsToEvidenceBlocks
from app.pipelines.steps.d_budget import (
    BuildNumberedDocumentBlocks,
    ComputeDataBudget,
    FitPublicationsToBudget,
)
from app.pipelines.steps.e_prompt import (
    AppendTopicClauseToInstruction,
    BuildPipelineUserPrompt,
    early_return_prompt_when_no_topic,
)
from app.pipelines.evidence_sources import source_dict_rows_from_publications_with_abstract
from app.pipelines.steps.g_topic import FilterPublicationsBySubject
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest


class OutputMatchingOnSubjectPipeline(BasePipeline):
    """All relevant output for a user-provided subject."""

    name: ClassVar[PipelineName] = PipelineName.outputMatchingOnSubject
    kind: ClassVar[PipelineKind] = "synthesis"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Load publications, filter by subject (G1), attach abstracts, then budget + numbering.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()
        self.filter_by_subject = FilterPublicationsBySubject(ai=ai)
        self.evidence_blocks = PublicationsToEvidenceBlocks()
        self.compute_budget = ComputeDataBudget()
        self.fit_publications = FitPublicationsToBudget()
        self.numbered_blocks = BuildNumberedDocumentBlocks()
        self.append_topic_clause = AppendTopicClauseToInstruction()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        topic = (req.topic or "").strip()
        instruction = PIPELINE_PROMPTS[self.name]
        # E2 query-mode appended up-front so the LLM is unambiguous about scope.
        if topic:
            instruction = await self.append_topic_clause.run(
                base_instruction=instruction, topic=topic, mode="query"
            )
        if not topic: #er is altijd een topic verplicht bij deze pipeline, maar als fallback voor de API:
            return await early_return_prompt_when_no_topic(
                build_prompt=self.build_prompt,
                req=req,
                pipeline_instruction=instruction,
                fallback_section=LABELS.fallback_no_publications,
                state=state,
            )

        # A1 → A2 → G1: fetch a wide publication pool for the entity, then keep
        # only papers whose subject matches the user topic via vector similarity.
        # No fallback head here: if nothing matches, evidence stays empty.
        outcome = await load_wide_pool_and_filter_by_subject(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            filter_step=self.filter_by_subject,
            req=req,
            topic=topic,
            pool_limit=TOPIC_FILTER_CANDIDATE_POOL,
            g1_top_k=G1_DEFAULT_VECTOR_TOP_K,
            empty_evidence_fallback_head=None,
        )
        filtered = outcome.evidence_publications

        # A3 → A4 → A5: resolve DOIs, fetch abstracts, attach text to each row.
        items = await attach_abstracts_for_evidence_bundle(
            publications=filtered,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
        )

        # D1 → D3 → D4: turn publications into evidence tuples, cap by token
        # budget for this entity/instruction, then trim to what fits.
        evidence_tuples = await self.evidence_blocks.run(items)
        budget = await self.compute_budget.run(
            entity=req.entity, pipeline_instruction=instruction
        )
        fit_result = await self.fit_publications.run(
            evidence=evidence_tuples, budget_tokens=budget
        )
        fitted = fit_result.blocks
        state.debug["data_budget_tokens"] = budget
        state.debug["pubs_stripped_from_budget"] = fit_result.pubs_stripped_from_budget
        # Numbered document blocks for the prompt; use a label when nothing fit.
        documents_block = (
            await self.numbered_blocks.run(fitted) if fitted else LABELS.fallback_no_publications
        )

        # Debug and SSE sources align with the papers actually included after budgeting.
        state.debug["retrieval_strategy"] = "vector_topic"
        state.debug["topic"] = topic
        state.debug["filtered_count"] = len(outcome.g1_filtered)
        state.sources = source_dict_rows_from_publications_with_abstract(items[: len(fitted)])
        # E1: assemble the final user prompt with the documents section.
        return await self.build_prompt.run(
            entity=req.entity,
            pipeline_instruction=instruction,
            language=req.language,
            sections=[documents_block],
        )
