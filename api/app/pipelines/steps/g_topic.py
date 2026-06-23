# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""G-series steps (G1–G6): topic filters, external scopes, light evidence packs, and stubs.

G1 narrows publications to a subject. G2 marks which partners count as "external".
G3 counts partners across papers. G4 chooses titles-only vs titles+abstracts packs.
G5 is a small helper that streams an answer from ready-made text. G6 is a placeholder
for future theme tagging.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from fastapi.responses import StreamingResponse

from app.pipelines.constants import G1_DEFAULT_VECTOR_TOP_K
from app.pipelines.base import PipelineKind, PipelineStep, SyncPipelineStep
from app.pipelines.models import (
    EvidencePack,
    ExternalScope,
    PartnerDimension,
    PublicationWithAbstract,
    SubjectFilterMethod,
    ThemeDistribution,
)
from app.pipelines.steps.f_llm import (
    SelectLlmSamplingOptions,
    SelectSystemPromptForPipelineKind,
    StreamTwoPhaseLlmResponse,
)
from app.prompts import PipelineName, pipeline_includes_summary, summary_system_prompt_for
from app.schemas.ai import EntityRef
from app.schemas.entities import Publication
from app.services.ai import AIService


@dataclass
class G1Result:
    """Return type for G1 — keeps the filtered publication list together with
    the per-DOI similarity scores when the vector path was used."""

    filtered_publications: list[Publication]
    scores: dict[str, float] | None = None


class FilterPublicationsBySubject(PipelineStep):
    """G1 — filterPublicationsBySubject.

    Takes a list of publications (e.g. all papers by one researcher) and a
    subject (e.g. "machine learning"). Returns only the papers that look
    relevant to that subject.

    G1 never loads extra papers from the database — it only filters the list
    you pass in.

    Pick how a paper counts as relevant (`method`):

      - `vector` (default): Uses embeddings and a vector index. The system
        finds the `top_k` papers whose text is closest in MEANING to the
        subject, for the given entity. From your input list, only papers
        whose DOI appears in that set are kept. Similarity scores are
        returned per DOI. Needs `AIService`. Optional `year_from` / `year_to`
        limit which years are searched.

      - `rules`: Plain text match, no AI. Keeps a paper when the subject exactly
        appears in the title or category, ignoring upper/lower case. Handy
        for tests or when vector search is not available.

      - `llm_batch`: Planned: an LLM would judge each paper on-topic or not.
        Not built yet — raises `NotImplementedError`.
    """

    code = "G1"
    name = "filterPublicationsBySubject"

    def __init__(self, ai: AIService | None = None):
        # `ai` is optional because the rules-mode path does not need it; the
        # vector path validates presence at call time.
        self.ai = ai

    async def run(
        self,
        *,
        publications: list[Publication],
        subject: str,
        entity: EntityRef,
        language: str = "en",
        method: SubjectFilterMethod = "vector",
        top_k: int = G1_DEFAULT_VECTOR_TOP_K,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> G1Result:
        subject = (subject or "").strip()
        if not subject or not publications:
            # Defensive fast path: empty subject or no candidates → empty result.
            return G1Result(filtered_publications=[], scores=None)
        if method == "vector":
            return await self._vector_filter(
                publications, subject, entity, language, top_k, year_from, year_to
            )
        if method == "rules":
            return self._rules_filter(publications, subject)
        if method == "llm_batch":
            # Hook for future development; signalled explicitly so callers can
            # decide whether to fall back or error out.
            raise NotImplementedError("G1 llm_batch mode is not implemented yet.")
        raise ValueError(f"Unknown G1 method: {method!r}")

    async def _vector_filter(
        self,
        publications: list[Publication],
        subject: str,
        entity: EntityRef,
        language: str,
        top_k: int,
        year_from: int | None,
        year_to: int | None,
    ) -> G1Result:
        if self.ai is None:
            raise RuntimeError("G1 vector mode requires an AIService instance.")
        similar = await self.ai.get_similar_publications(
            subject,
            language,
            entity,
            top_k=top_k,
            hyde_text=None,
            year_from=year_from,
            year_to=year_to,
        )
        # Score lookup keyed by DOI lets us preserve scores on the filtered output.
        scores = {row["doi"]: float(row.get("score") or 0.0) for row in similar}
        # Intersection by DOI preserves the publication objects (with versions
        # and clean titles) rather than the bare dicts returned by vector search.
        keep = {row["doi"] for row in similar}
        filtered = [pub for pub in publications if pub.doi in keep]
        return G1Result(filtered_publications=filtered, scores=scores)

    @staticmethod
    def _rules_filter(publications: list[Publication], subject: str) -> G1Result:
        needle = subject.lower()
        result: list[Publication] = []
        for pub in publications:
            haystack = " ".join(filter(None, [pub.title, pub.category])).lower()
            if needle in haystack:
                result.append(pub)
        return G1Result(filtered_publications=result, scores=None)


class FilterToExternalCollaborationScope(SyncPipelineStep):
    """G2 — filterToExternalCollaborationScope.

    Applies the product's "external" definition to a list of co-authoring
    edges, keeping only partners outside the anchor entity's chosen scope
    (own org, own department, or non-university). Operates on a generic dict
    edge shape (`{"author_id" | "organization_id" | "department_id", ...}`)
    so the cypher layer chooses how to populate the fields.
    """

    code = "G2"
    name = "filterToExternalCollaborationScope"

    def _run(
        self,
        *,
        input_kind: str,
        items: list[dict[str, Any]],
        scope: ExternalScope,
        anchor_entity: EntityRef,
        own_org_id: str | None = None,
        own_department_id: str | None = None,
        own_university_id: str | None = None,
    ) -> list[dict[str, Any]]:
        # `input_kind` is reserved for future divergence between publication-shape
        # and edge-shape inputs; today the per-row predicate is the same and
        # callers normalise to the dict form before invoking this step.
        del input_kind
        del anchor_entity
        if scope == "outside_own_org":
            ref = own_org_id
            key = "organization_id"
        elif scope == "outside_own_department":
            ref = own_department_id
            key = "department_id"
        elif scope == "non_university":
            ref = own_university_id
            key = "university_id"
        else:
            raise ValueError(f"Unknown external scope: {scope!r}")
        # If the anchor reference is unknown we cannot filter — return items
        # unchanged so the caller has a chance to log/handle the missing scope.
        if ref is None:
            return list(items)
        return [item for item in items if item.get(key) and item[key] != ref]


class AggregatePartnersFromPublications(SyncPipelineStep):
    """G3 — aggregatePartnersFromPublications.

    Counts how many times each partner (person or organisation) co-occurs
    across the filtered publication set. The dimension flag picks the field
    that drives the aggregation; the output is sorted descending and exposes
    both structured rows (for further processing) and ready-to-emit lines.
    """

    code = "G3"
    name = "aggregatePartnersFromPublications"

    def _run(
        self,
        *,
        publications: list[dict[str, Any]],
        dimension: PartnerDimension,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        counts: Counter[str] = Counter()
        # Each publication is expected to expose either `authors` (list of
        # display strings) or `organizations` (list of display strings),
        # depending on what the upstream cypher query populated.
        field = "authors" if dimension == "person" else "organizations"
        metric_label = "shared publications"
        for pub in publications:
            partners = pub.get(field) or []
            for partner in partners:
                if not partner:
                    continue
                counts[partner] += 1
        ranked = counts.most_common()
        rows: list[dict[str, Any]] = [
            {"display_name": name, "count": count, "kind": dimension}
            for name, count in ranked
        ]
        # The formatted lines pre-empt D9/D10 so callers can immediately budget-fit them.
        lines = [
            f"{i + 1}. **{row['display_name']}** \u2014 {row['count']} {metric_label}"
            for i, row in enumerate(rows)
        ]
        return rows, lines


class SelectEvidencePackForSubjectMining(SyncPipelineStep):
    """G4 — selectEvidencePackForSubjectMining.

    Switches between "titles only" and "titles + abstracts" based on the
    publication count vs a configured threshold. The output is a flat list of
    pre-formatted strings ready to drop into the user prompt — no Document
    numbering, no token budgeting (those are handled by the calling pipeline
    via D-series steps when needed).
    """

    code = "G4"
    name = "selectEvidencePackForSubjectMining"

    def _run(
        self,
        *,
        publication_count: int,
        threshold: int,
        publications_with_abstract: list[PublicationWithAbstract],
    ) -> EvidencePack:
        if publication_count > threshold:
            # Titles-only when there are too many entries to comfortably fit
            # abstracts; keeps the LLM focused without exhausting the budget.
            lines = [
                f"- {item.publication.title}"
                for item in publications_with_abstract
                if item.publication.title
            ]
            return EvidencePack(mode="titles_only", lines=lines)
        # Below the threshold we include abstracts so the LLM has the topical
        # signal needed for accurate top-5 topic classification.
        lines: list[str] = []
        for item in publications_with_abstract:
            title = item.publication.title or "(untitled)"
            lines.append(f"- {title}")
            if item.resolved_abstract:
                lines.append(f"  {item.resolved_abstract}")
        return EvidencePack(mode="titles_and_abstracts", lines=lines)


class SynthesizeStructuredAnswerFromEvidence(PipelineStep):
    """G5 — synthesizeStructuredAnswerFromEvidence.

    Thin convenience wrapper around F1+F2+F3 that takes an already-built
    evidence string + instruction and returns the streaming SSE response.
    Pipelines that just want to call the model with a single pre-assembled
    prompt can use this rather than wiring F-steps individually.
    """

    code = "G5"
    name = "synthesizeStructuredAnswerFromEvidence"

    def __init__(
        self,
        system_prompt_step: SelectSystemPromptForPipelineKind,
        options_step: SelectLlmSamplingOptions,
        stream_step: StreamTwoPhaseLlmResponse,
    ):
        self.system_prompt_step = system_prompt_step
        self.options_step = options_step
        self.stream_step = stream_step

    async def run(
        self,
        *,
        evidence_text: str,
        instruction: str,
        pipeline_kind: PipelineKind,
        pipeline_name: PipelineName,
        language: str = "en",
        request_start: float | None = None,
    ) -> StreamingResponse:
        # F1/F2 are synchronous; F3 wraps the streaming machinery.
        system_prompt = await self.system_prompt_step.run(pipeline_kind)
        options = await self.options_step.run(pipeline_name)
        user_prompt = evidence_text + "\n\n" + instruction
        # Mirror BasePipeline F3 wiring: per-pipeline preview prompt and include_summary flag.
        return await self.stream_step.run(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            language=language,
            llm_options=options,
            request_start=request_start,
            include_summary=pipeline_includes_summary(pipeline_name),
            summary_system_prompt=summary_system_prompt_for(pipeline_name),
        )


class ClassifyPublicationsIntoStrategicThemes(SyncPipelineStep):
    """G6 — future step: classify publications into named strategic themes (stub today).

    Returns an empty theme map and puts every publication in ``unclassified_count``
    until real theme definitions exist.
    """

    code = "G6"
    name = "classifyPublicationsIntoStrategicThemes"

    def _run(
        self,
        *,
        publications: list[Publication],
        themes: list[dict[str, Any]] | None = None,
    ) -> ThemeDistribution:
        del themes
        # Stub: every publication is "unclassified". Distribution map stays empty.
        return ThemeDistribution(
            entries={},
            unclassified_count=len(publications),
            summary_lines=[],
        )
