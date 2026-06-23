# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Pipeline that suggests external collaboration partners.

For an organisation: co-authors who are not members of that organisation,
ranked by how often they appear on shared publications.

For a person: find publications similar to that person's recent work (vector
search), then count how often each other author appears—excluding the person
themselves and, when we know it, people from the same organisation.

"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import ClassVar

from app.config import settings
from app.pipelines.constants import (
    EXTERNAL_PARTNERS_EMBED_CORPUS_MAX_CHARS,
    EXTERNAL_PARTNERS_MAX_DOIS_FOR_AUTHORS,
    EXTERNAL_PARTNERS_PERSON_PUBLICATION_POOL,
    EXTERNAL_PARTNERS_VECTOR_FETCH_LIMIT,
    EXTERNAL_PARTNERS_VECTOR_POOL_TOP_K,
    RANKED_LIST_CONTEXT_MAX_ROWS,
    TITLES_ONLY_PROMPT_THRESHOLD,
)
from app.pipelines.models import PublicationWithAbstract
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
    FetchRankedExternalCollaboratorsForOrganization,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
    format_ranked_person_lines,
    trim_ranked_rows_for_llm_context,
)
from app.pipelines.steps.e_prompt import BuildPipelineUserPrompt
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest
from app.schemas.entities import Publication
from app.utils.formatters import clean_name

def _dedupe_dois_by_first_score(
    vector_rows: list[dict], *, max_dois: int
) -> list[tuple[str, float]]:
    """Keep the first occurrence of each DOI (best score) in encounter order."""
    seen: set[str] = set()
    out: list[tuple[str, float]] = []
    for row in vector_rows:
        doi = row.get("doi")
        if not doi or doi in seen:
            continue
        seen.add(doi)
        out.append((doi, float(row.get("score") or 0.0)))
        if len(out) >= max_dois:
            break
    return out


def _build_embedding_corpus(items: list[PublicationWithAbstract], max_chars: int) -> str:
    """Flatten titles and abstracts into one string for a single embed() call."""
    parts: list[str] = []
    total = 0
    for item in items:
        title = (item.publication.title or "").strip()
        abstract = (item.resolved_abstract or "").strip()
        block = title
        if abstract:
            block = f"{title}\n{abstract}" if title else abstract
        if not block:
            continue
        chunk = block + "\n\n"
        if total + len(chunk) > max_chars:
            remaining = max_chars - total
            if remaining > 20:
                parts.append(chunk[:remaining])
            break
        parts.append(chunk)
        total += len(chunk)
    return "".join(parts).strip()


def _sort_topic_person_rows(rows: list[dict]) -> list[dict]:
    """Stable descending sort on topicMatchScore, then name."""
    return sorted(
        rows,
        key=lambda row: (
            -int(row.get("topicMatchScore") or 0),
            (row.get("rawName") or "").lower(),
        ),
    )


def _aggregate_topic_match_scores_by_author(
    doi_scores: list[tuple[str, float]],
    author_rows: list[dict],
    anchor_id: str,
) -> tuple[dict[str, int], dict[str, str]]:
    """Sum similarity-derived weights per author on similar DOIs; skip the anchor person."""
    by_doi: dict[str, list[dict]] = defaultdict(list)
    for row in author_rows:
        by_doi[row["doi"]].append(row)

    scores: dict[str, int] = defaultdict(int)
    names: dict[str, str] = {}
    for doi, sim in doi_scores:
        contrib = int(sim * 1000)
        for ar in by_doi.get(doi, []):
            aid = str(ar["author_id"])
            if aid == anchor_id:
                continue
            scores[aid] += contrib
            if aid not in names and ar.get("rawName"):
                names[aid] = str(ar["rawName"])
    return scores, names


def _topic_rank_rows_from_author_scores(
    scores: dict[str, int], names: dict[str, str]
) -> list[dict]:
    """Turn per-author score maps into rows before the final stable sort."""
    rows: list[dict] = []
    for pid, score in scores.items():
        raw_name = names.get(pid)
        if not raw_name:
            continue
        rows.append({"rawName": raw_name, "topicMatchScore": score, "author_id": pid})
    return rows


def _entity_mentions_from_ranked_person_rows(rows: list[dict]) -> list[dict[str, str]]:
    """Shape ranked collaborator rows into SSE `entity_mentions` for clickable names in the UI."""
    mentions: list[dict[str, str]] = []
    for row in rows:
        aid = row.get("author_id")
        raw = row.get("rawName")
        if not aid or not raw:
            continue
        label = clean_name(raw)
        if not label:
            continue
        mentions.append({"id": str(aid), "type": "person", "label": label})
    return mentions


class ExternalCollaborationPartnersPipeline(BasePipeline):
    """Rank external people: graph overlap for organisations; vector topic match for persons."""

    name: ClassVar[PipelineName] = PipelineName.externalCollaborationPartners
    kind: ClassVar[PipelineKind] = "ranked_list"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Organisation path: ranked external people from the graph.
        self.fetch_org_external = FetchRankedExternalCollaboratorsForOrganization(connections)
        # Person path: seed publications + abstracts, then global vector similarity.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()
        # Shared ranked-list formatting for both entity types.
        self.compute_budget = ComputeDataBudget()
        self.fit_ranked = FitRankedLinesToBudget()
        self.wrap_section = WrapRankedSectionWithHeader()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        instruction = PIPELINE_PROMPTS[self.name]

        if req.entity.type == "organization":
            # Organisation path: classic external co-authors ranked by shared publications.
            rows = await self.fetch_org_external.run(
                organization_id=req.entity.id, limit=RANKED_LIST_CONTEXT_MAX_ROWS
            )
            rows = trim_ranked_rows_for_llm_context(
                rows, "sharedPubs", max_rows=RANKED_LIST_CONTEXT_MAX_ROWS
            )
            state.entity_mentions = _entity_mentions_from_ranked_person_rows(rows)
            lines = format_ranked_person_lines(
                rows, "sharedPubs", "shared publications"
            )
            label = LABELS.section_external_collabs_ranked
            fallback = LABELS.fallback_no_external_collabs
            retrieval_strategy = "graph_ranked"
        else:
            # Person path: embed corpus → global vector hits → authors → org filter → scores.
            rows = await self._ranked_topic_external_person_rows(req, state)
            rows = trim_ranked_rows_for_llm_context(
                rows, "topicMatchScore", max_rows=RANKED_LIST_CONTEXT_MAX_ROWS
            )
            state.entity_mentions = _entity_mentions_from_ranked_person_rows(rows)
            lines = format_ranked_person_lines(
                rows, "topicMatchScore", "topic match score"
            )
            label = LABELS.section_external_partners_topic_ranked
            fallback = LABELS.fallback_no_external_collabs
            retrieval_strategy = "vector_global_topic"

        return await finalize_ranked_list_user_prompt(
            req=req,
            state=state,
            instruction=instruction,
            lines=lines,
            section_label=label,
            fallback_when_empty=fallback,
            compute_budget=self.compute_budget,
            fit_ranked=self.fit_ranked,
            wrap_section=self.wrap_section,
            build_prompt=self.build_prompt,
            retrieval_strategy=retrieval_strategy,
        )

    async def _load_person_publications_and_topic_corpus(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> tuple[list[Publication], str] | None:
        """Fetch the anchor's publications, optionally attach abstracts, and build the embed text."""
        publications = await fetch_publications_year_desc_for_request(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            req=req,
            limit=EXTERNAL_PARTNERS_PERSON_PUBLICATION_POOL,
        )
        if not publications:
            state.debug["topic_rank_stage"] = "no_publications"
            return None

        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            titles_only_when_over=TITLES_ONLY_PROMPT_THRESHOLD,
        )

        corpus = _build_embedding_corpus(items, EXTERNAL_PARTNERS_EMBED_CORPUS_MAX_CHARS)
        if len(corpus) < 20:
            state.debug["topic_rank_stage"] = "corpus_too_short"
            return None
        return publications, corpus

    async def _global_vector_doi_scores_for_topic_corpus(
        self, corpus: str, exclude_dois: tuple[str, ...], state: PipelineRunState
    ) -> list[tuple[str, float]] | None:
        """Embed the corpus, query global similar publications, threshold, and dedupe by DOI."""
        embedding = await self.ai.embed(corpus)
        vec_rows = await asyncio.to_thread(
            self.publications.find_similar_by_vector_global,
            embedding,
            top_k=EXTERNAL_PARTNERS_VECTOR_POOL_TOP_K,
            fetch_limit=EXTERNAL_PARTNERS_VECTOR_FETCH_LIMIT,
            exclude_dois=exclude_dois,
        )
        state.debug["topic_vector_raw"] = len(vec_rows)

        filtered = [
            r
            for r in vec_rows
            if float(r.get("score") or 0.0) >= settings.VECTOR_SIMILARITY_THRESHOLD
        ]
        state.debug["topic_vector_after_threshold"] = len(filtered)

        doi_scores = _dedupe_dois_by_first_score(filtered, max_dois=EXTERNAL_PARTNERS_MAX_DOIS_FOR_AUTHORS)
        if not doi_scores:
            state.debug["topic_rank_stage"] = "no_vector_hits"
            return None
        return doi_scores

    async def _drop_topic_scores_for_own_org_authors(
        self, scores: dict[str, int], own_orgs: list[str]
    ) -> None:
        """Remove authors who belong to the anchor's own organisation(s) from the score map."""
        if not own_orgs:
            return
        internal = await asyncio.to_thread(
            self.connections.get_person_ids_in_own_orgs,
            list(scores.keys()),
            own_orgs,
        )
        for pid in internal:
            scores.pop(pid, None)

    async def _ranked_topic_external_person_rows(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> list[dict]:
        """Build `{rawName, topicMatchScore, author_id}` rows for people outside the anchor orgs."""
        anchor_id = req.entity.id

        loaded = await self._load_person_publications_and_topic_corpus(req, state)
        if loaded is None:
            return []
        publications, corpus = loaded

        own_orgs = await asyncio.to_thread(
            self.connections.get_person_own_org_values, anchor_id
        )
        state.debug["own_org_count"] = len(own_orgs)

        exclude_dois = tuple(await self.collect_dois.run(publications))
        doi_scores = await self._global_vector_doi_scores_for_topic_corpus(
            corpus, exclude_dois, state
        )
        if doi_scores is None:
            return []

        dois_ordered = [d for d, _ in doi_scores]
        author_rows = await asyncio.to_thread(
            self.publications.find_author_roots_for_dois, dois_ordered
        )

        scores, names = _aggregate_topic_match_scores_by_author(
            doi_scores, author_rows, anchor_id
        )
        await self._drop_topic_scores_for_own_org_authors(scores, own_orgs)

        rows = _topic_rank_rows_from_author_scores(scores, names)
        ranked = _sort_topic_person_rows(rows)
        state.debug["topic_rank_stage"] = "ok"
        return ranked
