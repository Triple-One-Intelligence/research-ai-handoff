# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared base for graph-backed ranked-list pipelines.

Products such as top collaborators and top organisations fetch pre-ranked rows
from Neo4j, format them as Markdown lines, and feed them to the LLM as a single
data section. Subclasses only implement ``_build_ranked_payload`` (fetch +
format + section label); this module owns the common prompt path
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import RANKED_LIST_CONTEXT_MAX_ROWS
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.ranked_prompt_helpers import finalize_ranked_list_user_prompt
from app.pipelines.steps.d_budget import (
    ComputeDataBudget,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
)
from app.pipelines.steps.e_prompt import AppendTopicClauseToInstruction, BuildPipelineUserPrompt
from app.prompts import PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest


@dataclass(frozen=True)
class RankedLinesPayload:
    """Pre-formatted ranked lines plus section metadata for the ranked-list layout."""

    lines: list[str]
    section_label: str
    fallback: str


class RankedGraphListPipeline(BasePipeline, ABC):
    """Shared glue for graph-backed ranked lists (top collaborators, top organisations).

    Subclasses attach their Neo4j ranked fetch steps in ``__init__`` and implement
    ``_build_ranked_payload`` to turn graph rows into Markdown lines.
    """

    kind: ClassVar[PipelineKind] = "ranked_list"
    name: ClassVar[PipelineName]

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Budgeting and layout are identical across person/org ranked products.
        self.compute_budget = ComputeDataBudget()
        self.fit_ranked = FitRankedLinesToBudget()
        self.wrap_section = WrapRankedSectionWithHeader()
        self.append_topic_clause = AppendTopicClauseToInstruction()
        self.build_prompt = BuildPipelineUserPrompt()

    @abstractmethod
    async def _build_ranked_payload(self, req: PipelineRequest, *, pool: int) -> RankedLinesPayload:
        """Load + format ranked rows into prompt lines and pick section label + empty fallback."""

        raise NotImplementedError

    async def build_user_prompt(self, req: PipelineRequest, state: PipelineRunState) -> str:
        """Apply optional topic framing, token fit, and E1 assembly."""

        instruction = PIPELINE_PROMPTS[self.name]
        topic = (req.topic or "").strip()
        if topic:
            instruction = await self.append_topic_clause.run(
                base_instruction=instruction, topic=topic, mode="query"
            )

        pool = RANKED_LIST_CONTEXT_MAX_ROWS
        payload = await self._build_ranked_payload(req, pool=pool)

        retrieval_strategy = "graph_ranked_topic_hint" if topic else "graph_ranked"
        extra_debug = {"ranked_list_topic_shapes_instruction_only": True} if topic else None
        return await finalize_ranked_list_user_prompt(
            req=req,
            state=state,
            instruction=instruction,
            lines=payload.lines,
            section_label=payload.section_label,
            fallback_when_empty=payload.fallback,
            compute_budget=self.compute_budget,
            fit_ranked=self.fit_ranked,
            wrap_section=self.wrap_section,
            build_prompt=self.build_prompt,
            retrieval_strategy=retrieval_strategy,
            extra_debug=extra_debug,
        )
