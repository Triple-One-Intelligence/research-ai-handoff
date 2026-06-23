# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""E-series steps (E1–E3): stitch the final user message and optional topic hints.

E1 joins entity text, data sections, the pipeline instruction, and the language line.
E2 appends a topic sentence in either "search focus" or "honest if no link" mode.
E3 adds short guard-rail lines for recent-publication list mode.
"""

from __future__ import annotations

from typing import Literal

from app.pipelines.base import PipelineRunState, SyncPipelineStep
from app.prompts import LANGUAGE_ADJECTIVES, LANGUAGE_PROMPT
from app.schemas.ai import EntityRef, PipelineRequest


def topic_vector_empty_instruction_recent_list(topic: str) -> str:
    """E3 text when a topic vector filter returned no hits but graph fallbacks list publications."""

    return (
        "INSTRUCTION: No publications matching the topic '{topic}' were found for this entity. "
        "List the available publications below as usual. "
        "Then end your response with exactly one sentence stating that no publications about "
        "'{topic}' were found for this researcher."
    ).format(topic=topic)


def topic_vector_empty_instruction_layman_summary(
    topic: str, *, entity_type: Literal["person", "organization"]
) -> str:
    """Extra user-data section for layman/CV when G1 had no hits but general publications are shown."""

    entity_role = "researcher" if entity_type == "person" else "organisation"
    return (
        f"INSTRUCTION: No publications matching the topic '{topic}' were "
        "found for this entity. The publications above are the entity's "
        "general output and may not be related to the topic. End the answer "
        "with one short sentence stating that no publications about "
        f"'{topic}' were found for this {entity_role}."
    )


def no_publication_documents_instruction_layman_summary(
    *, entity_type: Literal["person", "organization"]
) -> str:
    """Extra user-data section when no numbered Document blocks reach the LLM (layman/CV)."""

    entity_role = "researcher" if entity_type == "person" else "organisation"
    return (
        "INSTRUCTION: No publication documents are in context for this "
        f"{entity_role}. Do not describe research themes or fields, do not use [N] "
        "citations, and do not claim an overview of research output or invent "
        "publications. State briefly that no publication records are available in "
        "the portal. You may mention affiliations or collaborators from graph context "
        "only as organisational facts, without inferring research topics. For layman "
        "summary, use only the Introduction / Closing layout described in the pipeline "
        "instruction; for CV, omit publication-dependent sections."
    )


async def early_return_prompt_when_no_topic(
    *,
    build_prompt: BuildPipelineUserPrompt,
    req: PipelineRequest,
    pipeline_instruction: str,
    fallback_section: str,
    state: PipelineRunState,
) -> str:
    """Short-circuit when a pipeline requires a topic but received none; records debug for the panel."""

    state.debug["retrieval_strategy"] = "noop_no_topic"
    return await build_prompt.run(
        entity=req.entity,
        pipeline_instruction=pipeline_instruction,
        language=req.language,
        sections=[fallback_section],
    )


class BuildPipelineUserPrompt(SyncPipelineStep):
    """E1 — buildPipelineUserPrompt.

    Mirrors the legacy `_build` helper exactly: prepends the entity context
    sentence, then any non-empty data sections, then the pipeline instruction,
    and finally the language block — separated by double newlines.
    """

    code = "E1"
    name = "buildPipelineUserPrompt"

    def _run(
        self,
        *,
        entity: EntityRef,
        pipeline_instruction: str,
        language: str = "en",
        sections: list[str] | None = None,
    ) -> str:
        # Unknown language codes degrade gracefully to English — matches the
        # legacy `LANGUAGE_ADJECTIVES.get(language, "english")` fallback.
        language_adjective = LANGUAGE_ADJECTIVES.get(language, "english")
        language_prompt = LANGUAGE_PROMPT.format(language=language_adjective)
        parts = [entity.context_text(), *(sections or []), pipeline_instruction, language_prompt]
        # Drop None / empty strings the same way `_build`'s `filter(None, …)` did.
        return "\n\n".join(p for p in parts if p)


# Mode label for E2 — `"query"` makes the topic a search/focus directive,
# `"hint"` asks the LLM to assess relevance and honestly say so when no link exists.
TopicMode = Literal["query", "hint"]


class AppendTopicClauseToInstruction(SyncPipelineStep):
    """E2 — appendTopicClauseToInstruction.

    Two modes mirror the router's existing behaviour:
      - `"query"` (e.g. recent_publications): focus on this topic explicitly.
      - `"hint"` (layman-style summary): if there is no link, say so —
        the strict wording prevents hallucination on graph-first small sets.
    """

    code = "E2"
    name = "appendTopicClauseToInstruction"

    _QUERY_TEMPLATE = "Focus specifically on the topic or research area: {topic}"
    _HINT_TEMPLATE = (
        "The user is interested in the topic: {topic}. "
        "If the entity's work is clearly related to this topic based on the available context, "
        "focus on that aspect. If there is no clear connection, explicitly state that."
    )

    def _run(self, *, base_instruction: str, topic: str, mode: TopicMode) -> str:
        topic = (topic or "").strip()
        if not topic:
            # Empty topic is a no-op: callers should normally pre-check this,
            # but defensive handling keeps the step safe in pipeline compositions.
            return base_instruction
        if mode == "query":
            clause = self._QUERY_TEMPLATE.format(topic=topic)
        elif mode == "hint":
            clause = self._HINT_TEMPLATE.format(topic=topic)
        else:
            raise ValueError(f"Unsupported topic mode: {mode!r}")
        # Double newline matches the legacy router's `pipeline_prompt += "\n\n…"` join.
        return base_instruction + "\n\n" + clause


class AnnotateListPipelineInstructions(SyncPipelineStep):
    """E3 — annotateListPipelineInstructions.

    Adds metadata fragments for list-style pipelines:
      - an explicit "Publications available in context: N" count so the LLM
        cannot pad the list, and
      - a fallback INSTRUCTION block when a topic vector search returned
        nothing but the prompt still contains graph fallback publications.
    """

    code = "E3"
    name = "annotateListPipelineInstructions"

    _COUNT_TEMPLATE = (
        "Publications available in context: {n} "
        "(complete list — do not add entries beyond these)."
    )

    def _run(
        self,
        *,
        fitted_document_count: int,
        topic: str | None,
        topic_vector_empty: bool,
    ) -> list[str]:
        fragments: list[str] = []
        if fitted_document_count > 0:
            fragments.append(self._COUNT_TEMPLATE.format(n=fitted_document_count))
        if topic and topic_vector_empty:
            fragments.append(topic_vector_empty_instruction_recent_list(topic))
        return fragments
