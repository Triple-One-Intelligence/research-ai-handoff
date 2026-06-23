# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Layman summary pipeline: plain-language profile with graph context + smart publication pick.

Flow in short: load publications and graph bullets, choose graph-first vs T1/T2-mined
evidence (or topic filter when the user typed a subject), fit evidence to the token
budget, number documents, then call the normal LLM streaming stack. Details stay in
``docs/pipeline-stappen-en-pipelines.md``.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState, RetrievalStrategy
from app.pipelines.constants import (
    GRAPH_FIRST_THRESHOLD,
    HYDE_CONTEXT_TITLE_SEED,
    SUMMARY_HYDE_CONTEXT_PUB_SEED,
    SUMMARY_GRAPH_SECTION_LIMIT,
    SUMMARY_PUB_POOL,
    SUMMARY_TOPIC_FILTER_TOP_K,
    SUMMARY_VECTOR_TOP_K,
    TITLES_ONLY_PROMPT_THRESHOLD,
    PUBLICATION_POOL_LIMIT,
    TOPIC_FILTER_CANDIDATE_POOL,
)
from app.pipelines.graph_topics import (
    EVIDENCE_TOPICS_LIMIT,
    TOPIC_PROVENANCE_NOTE,
    graph_precomputed_research_areas_section,
    graph_ranked_research_topics,
)
from app.utils.topic_mining import (
    build_evidence_index_map,
    collect_supporting_doc_indices,
    format_topic_ranked_lines,
    remap_topic_rank_rows,
    wrap_precomputed_research_areas_section,
)
from app.pipelines.evidence_sources import (
    source_dict_rows_from_publications_with_abstract,
    source_dict_rows_from_vector_hits,
)
from app.pipelines.topic_wide_pool_filter import load_wide_pool_and_filter_by_subject
from app.pipelines.models import OrganizationGraphContext, PersonGraphContext
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    FetchAbstractsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
    fetch_publications_year_desc_for_request,
)
from app.pipelines.steps.b_graph import (
    FetchOrganizationGraphContext,
    FetchOrganizationMembers,
    FetchOrganizationRelatedOrganizations,
    FetchPersonAffiliations,
    FetchPersonGraphContext,
    FetchPersonProfile,
    FetchPersonTopCollaborators,
    RenderGraphContextSections,
)
from app.pipelines.steps.c_retrieval import (
    DecideRetrievalStrategy,
    GenerateHydeHypotheticalAbstract,
    PublicationsToEvidenceBlocks,
    VectorRetrievePublications,
    hyde_context_blocks_from_publications,
)
from app.pipelines.steps.d_budget import (
    BuildNumberedDocumentBlocks,
    ComputeDataBudget,
    FitPublicationsToBudget,
    ReserveBudgetForGraphSections,
)
from app.pipelines.steps.e_prompt import (
    AppendTopicClauseToInstruction,
    BuildPipelineUserPrompt,
    no_publication_documents_instruction_layman_summary,
    topic_vector_empty_instruction_layman_summary,
)
from app.pipelines.steps.g_topic import FilterPublicationsBySubject
from app.prompts import (
    LABELS,
    LAYMAN_ORGANIZATION_NARRATIVE_SUFFIX,
    PIPELINE_PROMPTS,
    PRECOMPUTED_RESEARCH_AREAS_INSTRUCTION_SUFFIX,
    PipelineName,
)
from app.schemas.ai import PipelineRequest


class LaymanSummaryPipeline(BasePipeline):
    """Layman / accessible-summary pipeline — runs full A/B/C/D/E/F chain."""

    name: ClassVar[PipelineName] = PipelineName.laymanSummary
    kind: ClassVar[PipelineKind] = "synthesis"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Build the step graph once per Pipeline instance. Each request reuses
        # them; steps are stateless (their state lives in `run`'s parameters).
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()

        self.person_context = FetchPersonGraphContext(
            affiliations=FetchPersonAffiliations(connections),
            collaborators=FetchPersonTopCollaborators(connections),
            profile=FetchPersonProfile(connections),
        )
        self.org_context = FetchOrganizationGraphContext(
            members=FetchOrganizationMembers(connections),
            related=FetchOrganizationRelatedOrganizations(connections),
        )
        self.render_graph = RenderGraphContextSections()

        self.decide_strategy = DecideRetrievalStrategy()
        self.hyde = GenerateHydeHypotheticalAbstract(ai)
        self.vector_retrieve = VectorRetrievePublications(ai)

        self.filter_by_subject = FilterPublicationsBySubject(ai=ai)
        self.evidence_blocks = PublicationsToEvidenceBlocks()

        self.compute_budget = ComputeDataBudget()
        self.reserve_budget = ReserveBudgetForGraphSections()
        self.fit_publications = FitPublicationsToBudget()
        self.numbered_blocks = BuildNumberedDocumentBlocks()

        self.append_topic_clause = AppendTopicClauseToInstruction()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        # Resolve the topic up-front: when set, evidence retrieval takes a
        # completely different (G1-filtered) path so the LLM never sees
        # off-topic publications. The graph context (affiliations / top
        # collaborators) is entity-level metadata and stays the same either
        # way, so we can fetch it concurrently with whichever evidence path
        # the topic decision selects.
        topic_hint = self._topic_hint(req)
        graph_task = asyncio.create_task(self._fetch_graph_context(req))
        mining_section = ""
        mining_debug: dict = {}

        if topic_hint:
            # Topic-set branch: wide-pool fetch + G1 vector filter, regardless
            # of pool size. This is what guarantees that the LLM only ever
            # works on publications matching the requested subject.
            mining_task = asyncio.create_task(self._fetch_and_mine_research_areas(req))
            evidence_items, source_dicts, topic_vector_empty = (
                await self._topic_filtered_evidence(req, topic_hint, state)
            )
            mining_section, mining_debug = await mining_task
        else:
            # No-topic branch: graph_first for small careers; T1/T2-mined
            # supporting papers when the entity has more than GRAPH_FIRST_THRESHOLD pubs.
            publications = await self._fetch_publications(req, limit=PUBLICATION_POOL_LIMIT)
            pub_count = len(publications)
            state.debug["graph_pub_count"] = pub_count
            state.debug["graph_first_threshold"] = GRAPH_FIRST_THRESHOLD

            if pub_count > GRAPH_FIRST_THRESHOLD:
                evidence_items, source_dicts, mining_section, mining_debug = (
                    await self._topic_mined_evidence(req, publications, state)
                )
            else:
                mining_task = asyncio.create_task(self._fetch_and_mine_research_areas(req))
                state.debug["retrieval_strategy"] = str(RetrievalStrategy.graph_first)
                state.debug["hyde_used"] = False
                evidence_items, source_dicts = await self._graph_first_evidence(publications)
                mining_section, mining_debug = await mining_task
            topic_vector_empty = False

        # Graph context is independent of which evidence path we took; collect
        # it now that the evidence is in hand so the budget step can see both.
        graph_context = await graph_task
        graph_sections = await self.render_graph.run(graph_context)
        graph_text = "\n\n".join(graph_sections)

        # C4 → tuples → D1/D2/D3 → D4
        evidence_tuples = await self.evidence_blocks.run(evidence_items)
        instruction = self._instruction_for_summary(req)
        if mining_section:
            # Layman: theme usage is in PIPELINE_PROMPTS. CV still needs the Research areas suffix.
            if self.name == PipelineName.cv:
                instruction = instruction + "\n\n" + PRECOMPUTED_RESEARCH_AREAS_INSTRUCTION_SUFFIX
            state.debug.update(
                {f"topic_mining_{key}": value for key, value in mining_debug.items()}
            )
        # Append the E2 topic clause (hint mode) BEFORE budgeting so the budget
        # step accounts for the slightly longer instruction text. We append it
        # whenever a topic is supplied — including the zero-hits fallback —
        # because the LLM still needs to know the user's focus and to be
        # honest if a section is unsupported by the (possibly unrelated)
        # fallback publications.
        if topic_hint:
            instruction = await self.append_topic_clause.run(
                base_instruction=instruction, topic=topic_hint, mode="hint"
            )
        total_budget = await self.compute_budget.run(
            entity=req.entity, pipeline_instruction=instruction
        )
        # Reserve graph bullets and the optional pre-computed theme block before D3
        # fits publications — otherwise T1/T2 output can consume the whole data budget
        # and leave no numbered Document blocks or SSE sources for the narrative.
        reserved_context = graph_text
        if mining_section:
            reserved_context = (
                f"{reserved_context}\n\n{mining_section}"
                if reserved_context
                else mining_section
            )
        publications_budget = await self.reserve_budget.run(
            total_budget_tokens=total_budget,
            graph_sections_text=reserved_context,
        )
        fit_result = await self.fit_publications.run(
            evidence=evidence_tuples, budget_tokens=publications_budget
        )
        fitted = fit_result.blocks
        state.debug["data_budget_tokens"] = total_budget
        state.debug["publication_budget_tokens"] = publications_budget
        state.debug["pubs_stripped_from_budget"] = fit_result.pubs_stripped_from_budget
        documents_block = (
            await self.numbered_blocks.run(fitted) if fitted else LABELS.fallback_no_abstracts
        )

        # No papers matched the topic: tell the model to say so instead of
        # pretending the fallback papers are about that topic.
        sections: list[str] = [graph_text]
        if mining_section:
            sections.append(mining_section)
        if fitted:
            sections.append(documents_block)
        if not fitted:
            # Keep graph and theme hints; only the numbered publication block is omitted.
            sections = [s for s in (graph_text, mining_section) if s]
            instruction = no_publication_documents_instruction_layman_summary(
                entity_type=req.entity.type
            )
        elif topic_hint and topic_vector_empty:
            sections.append(
                topic_vector_empty_instruction_layman_summary(
                    topic_hint, entity_type=req.entity.type
                )
            )

        # Populate `state.sources` so the SSE `sources` frame matches the
        # `Document [N]` indices in the prompt the LLM is about to see.
        state.sources = source_dicts[: len(fitted)] if fitted else []

        return await self.build_prompt.run(
            entity=req.entity,
            pipeline_instruction=instruction,
            language=req.language,
            sections=sections,
        )

    # -- helpers ------------------------------------------------------------

    def _base_instruction(self) -> str:
        # Pulled out so subclasses (NWO CV) can override the prompt key without
        # rewriting the whole pipeline body.
        return PIPELINE_PROMPTS[self.name]

    def _instruction_for_summary(self, req: PipelineRequest) -> str:
        """Return the pipeline instruction text, plus organisation-only layman rules when applicable.

        The organisation suffix keeps narrative profiles portfolio-wide and grounded in the
        supplied publications; it is also passed into HyDE / vector retrieval so the query matches
        that intent for large publication sets.
        """
        base = self._base_instruction()
        if req.entity.type == "organization" and self.name == PipelineName.laymanSummary:
            return base + "\n\n" + LAYMAN_ORGANIZATION_NARRATIVE_SUFFIX
        return base

    def _topic_hint(self, req: PipelineRequest) -> str | None:
        # `topic_hint` is treated as the user's focus subject for the layman /
        # CV synthesis pipelines: when supplied it switches retrieval to the
        # G1-filtered path so only on-topic publications reach the LLM.
        topic = (req.topic or "").strip()
        return topic or None

    async def _fetch_and_mine_research_areas(self, req: PipelineRequest) -> tuple[str, dict]:
        """Load a wide publication pool and aggregate HAS_TOPIC themes for stable hints."""
        publications = await self._fetch_publications(req, limit=PUBLICATION_POOL_LIMIT)
        if not publications:
            return "", {}
        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            titles_only_when_over=TITLES_ONLY_PROMPT_THRESHOLD,
        )
        return await graph_precomputed_research_areas_section(
            connections=self.connections,
            entity_id=req.entity.id,
            entity_type=req.entity.type,
            items=items,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
        )

    async def _fetch_publications(self, req: PipelineRequest, *, limit: int = SUMMARY_PUB_POOL):
        # The default limit matches the no-topic graph_first pool so existing
        # callers see no change; the topic path passes a larger limit so G1
        # has more candidates to filter against.
        return await fetch_publications_year_desc_for_request(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            req=req,
            limit=limit,
        )

    async def _fetch_graph_context(
        self, req: PipelineRequest
    ) -> PersonGraphContext | OrganizationGraphContext:
        # Entity-specific facade dispatch keeps the call site clean and reflects
        # the doc, which lists B1 and B2 as parallel sibling facades.
        if req.entity.type == "person":
            return await self.person_context.run(
                person_id=req.entity.id,
                affiliations_limit=SUMMARY_GRAPH_SECTION_LIMIT,
                collaborators_limit=SUMMARY_GRAPH_SECTION_LIMIT,
            )
        return await self.org_context.run(
            organization_id=req.entity.id,
            members_limit=SUMMARY_GRAPH_SECTION_LIMIT,
            related_orgs_limit=SUMMARY_GRAPH_SECTION_LIMIT,
        )

    async def _topic_mined_evidence(
        self,
        req: PipelineRequest,
        publications,
        state: PipelineRunState,
    ):
        """Select evidence from graph-topic supporting_doc_indices for large no-topic careers.

        Aggregates canonical HAS_TOPIC themes over the full wide pool, keeps the
        union of citation indices from ranked themes, and remaps pre-computed theme
        citations so they align with the numbered Document blocks in the final prompt.
        """
        # Attach abstracts across the pool so selected evidence carries them.
        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            titles_only_when_over=TITLES_ONLY_PROMPT_THRESHOLD,
        )
        _lines, mining_debug, rows = await graph_ranked_research_topics(
            connections=self.connections,
            entity_id=req.entity.id,
            entity_type=req.entity.type,
            items=items,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            limit=EVIDENCE_TOPICS_LIMIT,
            include_publication_count_in_lines=False,
        )
        selected_indices = collect_supporting_doc_indices(rows)

        state.debug["retrieval_strategy"] = str(RetrievalStrategy.topic_mined)
        state.debug["hyde_used"] = False

        if not selected_indices:
            # No graph topics with in-pool citations — fall back to recent graph head.
            state.debug["topic_mined_fallback"] = True
            fallback_items = items[:SUMMARY_PUB_POOL]
            source_dicts = source_dict_rows_from_publications_with_abstract(fallback_items)
            state.debug["topic_mined_selected_count"] = len(fallback_items)
            return fallback_items, source_dicts, "", mining_debug

        # Keep only publications cited by ranked themes; preserve year_desc order.
        selected_items = [
            items[doc_index - 1]
            for doc_index in selected_indices
            if 1 <= doc_index <= len(items)
        ]
        index_map = build_evidence_index_map(selected_indices)
        remapped_lines = format_topic_ranked_lines(
            remap_topic_rank_rows(rows, index_map),
            include_publication_count=False,
        )
        mining_section = wrap_precomputed_research_areas_section(
            [*remapped_lines, TOPIC_PROVENANCE_NOTE]
        )
        source_dicts = source_dict_rows_from_publications_with_abstract(selected_items)
        state.debug["topic_mined_fallback"] = False
        state.debug["topic_mined_selected_count"] = len(selected_items)
        return selected_items, source_dicts, mining_section, mining_debug

    async def _topic_filtered_evidence(
        self,
        req: PipelineRequest,
        topic: str,
        state: PipelineRunState,
    ):
        """Find publications that match the user's topic for the summary prompt.

        Returns evidence plus ``topic_vector_empty`` (True when nothing matched).

        If some papers match the topic, use only those. If none match, use a few
        recent papers anyway so the summary is not blank; ``topic_vector_empty``
        flags that case so ``run()`` can ask the model to say no topic match was found.
        """
        # Fetch many papers, then keep the ones that fit the topic. If none fit,
        # the loader still returns a handful of recent papers as a fallback.
        outcome = await load_wide_pool_and_filter_by_subject(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            filter_step=self.filter_by_subject,
            req=req,
            topic=topic,
            pool_limit=TOPIC_FILTER_CANDIDATE_POOL,
            g1_top_k=SUMMARY_TOPIC_FILTER_TOP_K,
            empty_evidence_fallback_head=HYDE_CONTEXT_TITLE_SEED,
        )
        # Nothing matched the topic.
        topic_vector_empty = len(outcome.g1_filtered) == 0
        # Debug fields kept aligned with the existing dashboards: the strategy
        # name mirrors the `vector_topic` / `vector_topic_fallback_graph` values
        # already used by the recent-publications pipeline.
        state.debug["graph_pub_count"] = len(outcome.candidates)
        state.debug["graph_first_threshold"] = GRAPH_FIRST_THRESHOLD
        state.debug["topic_candidate_pool_cap"] = TOPIC_FILTER_CANDIDATE_POOL
        state.debug["topic"] = topic
        state.debug["filtered_count"] = len(outcome.g1_filtered)
        state.debug["hyde_used"] = False

        if outcome.g1_filtered:
            # Topic matched: only those papers go into the summary.
            evidence_items, source_dicts = await self._graph_first_evidence(
                outcome.evidence_publications
            )
            state.debug["retrieval_strategy"] = str(RetrievalStrategy.vector_topic)
            return evidence_items, source_dicts, False

        # No topic match: summarize from recent fallback papers instead of
        # showing nothing. run() will tell the model to admit they are not on-topic.
        evidence_items, source_dicts = await self._graph_first_evidence(
            outcome.evidence_publications
        )
        state.debug["retrieval_strategy"] = str(RetrievalStrategy.vector_topic_fallback_graph)
        return evidence_items, source_dicts, topic_vector_empty

    async def _graph_first_evidence(self, publications):
        # A3 → A4 → A5: collect DOIs, fetch abstracts, attach to publications.
        evidence_items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
        )
        # Source dicts match the structured publication list used for SSE `sources`.
        source_dicts = source_dict_rows_from_publications_with_abstract(evidence_items)
        return evidence_items, source_dicts

    async def _vector_evidence(
        self,
        *,
        req: PipelineRequest,
        publications,
        state: PipelineRunState,
    ):
        # No-topic vector path: HyDE seeds a hypothetical abstract from the
        # most recent publications (titles plus abstracts when available), which is
        # then embedded as the search query so we retrieve papers representative of
        # the entity's current research direction.
        seed_publications = publications[:SUMMARY_HYDE_CONTEXT_PUB_SEED]
        seed_items = await attach_abstracts_for_evidence_bundle(
            publications=seed_publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
        )
        context_publication_blocks = hyde_context_blocks_from_publications(
            seed_items,
            max_items=SUMMARY_HYDE_CONTEXT_PUB_SEED,
        )
        instruction_seed = self._instruction_for_summary(req)
        hyde_text = await self.hyde.run(
            prompt=instruction_seed,
            language=req.language,
            entity=req.entity,
            context_publication_blocks=context_publication_blocks,
        )
        state.debug["hyde_used"] = True
        state.debug["hyde_text"] = hyde_text
        state.debug["hyde_seed_pub_count"] = len(context_publication_blocks)

        # C3: vector retrieval scoped to the entity.
        similar = await self.vector_retrieve.run(
            query=instruction_seed,
            entity=req.entity,
            language=req.language,
            top_k=SUMMARY_VECTOR_TOP_K,
            hyde_text=hyde_text,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
        )
        source_dicts = source_dict_rows_from_vector_hits(similar)
        return list(similar), source_dicts
