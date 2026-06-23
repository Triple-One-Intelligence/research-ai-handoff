# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Ranked-list prompt assembly shared by graph-ranked and topic-ranked products."""

from __future__ import annotations

from typing import Any

from app.pipelines.base import PipelineRunState
from app.pipelines.steps.d_budget import (
    ComputeDataBudget,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
)
from app.pipelines.steps.e_prompt import BuildPipelineUserPrompt
from app.schemas.ai import PipelineRequest


async def finalize_ranked_list_user_prompt(
    *,
    req: PipelineRequest,
    state: PipelineRunState,
    instruction: str,
    lines: list[str],
    section_label: str,
    fallback_when_empty: str,
    compute_budget: ComputeDataBudget,
    fit_ranked: FitRankedLinesToBudget,
    wrap_section: WrapRankedSectionWithHeader,
    build_prompt: BuildPipelineUserPrompt,
    retrieval_strategy: str,
    extra_debug: dict[str, Any] | None = None,
) -> str:
    """Run D1→D9/D10 token fit, wrap the ranked section, attach debug, then E1."""

    budget = await compute_budget.run(entity=req.entity, pipeline_instruction=instruction)
    fitted = await fit_ranked.run(lines=lines, budget_tokens=budget)
    section = (
        await wrap_section.run(section_label=section_label, fitted_lines=fitted)
        if fitted
        else fallback_when_empty
    )
    state.debug["retrieval_strategy"] = retrieval_strategy
    state.debug["ranked_list_count"] = len(fitted)
    if extra_debug:
        state.debug.update(extra_debug)
    return await build_prompt.run(
        entity=req.entity,
        pipeline_instruction=instruction,
        language=req.language,
        sections=[section],
    )
