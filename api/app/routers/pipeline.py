# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Streaming SSE endpoint for the prompt pipelines."""

import inspect
import logging
import time
from typing import Annotated, Callable

from fastapi import APIRouter, Depends, HTTPException

from app.config import (
    LLM_OPTS_FACTUAL_LIST,
    LLM_OPTS_FACTUAL_PROSE,
    LLM_OPTS_SYNTHESIS,
    hyde_model,
    settings,
)
from app.prompts import get_pipeline_prompt
from app.schemas.ai import PipelineRequest
from app.services import pipeline as pipeline_service_module
from app.services.pipeline import PipelineService
from app.utils.budget import tokens

log = logging.getLogger(__name__)
router = APIRouter()

PipelineServiceDep = Annotated[PipelineService, Depends()]

# Each entry maps pipeline type → unbound PipelineService method.
#
# Storing unbound method references rather than method name strings means a typo or a
# missing method raises an AttributeError at import time rather than silently passing
# validation and crashing on the first real request.
#
# To add a new pipeline: add one entry here, one method on PipelineService, and
# NL/EN prompt strings in prompts.py.
_PIPELINES: dict[str, Callable] = {
    "executiveSummary": PipelineService.executive_summary_context,
    "laymanSummary": PipelineService.layman_summary_context,
    "cv": PipelineService.cv_context,
    "topOrganizations": PipelineService.top_organizations_context,
    "topCollaborators": PipelineService.top_collaborators_context,
    "recentPublications": PipelineService.recent_publications_context,
}

# Precomputed at import time: pipeline names whose context builder accepts year_from.
# Avoids an inspect.signature() call on every request. Still discovered by reflection so
# adding a new year-aware pipeline just needs a matching signature, no list edit here.
_PIPELINES_ACCEPTING_YEAR: frozenset[str] = frozenset(
    name for name, fn in _PIPELINES.items()
    if "year_from" in inspect.signature(fn).parameters
)

# Per-pipeline sampling presets merged into the Ollama chat options.
# Synthesis pipelines (executive summary, CV) benefit from slight creativity; factual
# pipelines are locked down to minimise fabrication. See app.config for the rationale
# behind each preset's specific values.
_PIPELINE_LLM_OPTS: dict[str, dict] = {
    "executiveSummary": LLM_OPTS_SYNTHESIS,
    "laymanSummary": LLM_OPTS_SYNTHESIS,
    "cv": LLM_OPTS_SYNTHESIS,
    "topOrganizations": LLM_OPTS_FACTUAL_LIST,
    "topCollaborators": LLM_OPTS_FACTUAL_LIST,
    "recentPublications": LLM_OPTS_FACTUAL_PROSE,
}


@router.post("/pipeline/{prompt_type}")
async def pipeline(prompt_type: str, req: PipelineRequest, service: PipelineServiceDep):
    """Build prompt context and return a streaming two-phase pipeline response.

    Raises:
        HTTPException: With 404 for unknown pipeline types, 400 for invalid entity/pipeline
            combinations, and 503 when context retrieval fails.
    """
    if prompt_type not in _PIPELINES:
        raise HTTPException(status_code=404, detail=f"Unknown pipeline: {prompt_type}")
    if prompt_type == "cv" and req.entity.type != "person":
        raise HTTPException(
            status_code=400,
            detail="CV pipeline is only available for person entities",
        )

    context_fn = _PIPELINES[prompt_type]
    # The frontend sends a locale-specific prompt tailored to the entity; fall back to the
    # backend's language-aware prompt from app.prompts when absent so older clients keep working.
    user_prompt = req.prompt or get_pipeline_prompt(prompt_type, req.language)

    # Only pipelines whose context builder accepts year_from/year_to receive the filter.
    # Membership check is against a set precomputed at module load.
    context_kwargs: dict = {"language": req.language}
    context_fn_bound = getattr(service, context_fn.__name__)
    if prompt_type in _PIPELINES_ACCEPTING_YEAR:
        context_kwargs["year_from"] = req.publication_year_from
        context_kwargs["year_to"] = req.publication_year_to

    debug_sink: dict | None = {} if settings.PIPELINE_DEBUG else None
    token = pipeline_service_module.set_debug_sink(debug_sink)
    t_context0 = time.perf_counter()
    try:
        # context_fn fetches graph data and builds the full system prompt string.
        # Separated from service.stream_two_phase so retrieval errors return 503 rather than
        # a broken stream. Called via getattr so dependency-overridden mocks in tests receive
        # the call on their own method rather than the unbound function with self=mock.
        system_prompt = await context_fn_bound(req.entity, user_prompt, **context_kwargs)
    except Exception:
        log.exception("Pipeline retrieval failed for %s", prompt_type)
        raise HTTPException(status_code=503, detail="Pipeline retrieval failed")
    finally:
        # Record total context-build time BEFORE resetting the sink so the DebugPanel
        # can surface it under its Timings summary (`context_build_total_ms`).
        pipeline_service_module.record_timing(
            "context_build_total_ms", (time.perf_counter() - t_context0) * 1000.0
        )
        pipeline_service_module.reset_debug_sink(token)

    llm_opts = _PIPELINE_LLM_OPTS.get(prompt_type)
    log.debug(
        "Pipeline '%s': system_prompt=%d chars, user_prompt=%d chars, llm_opts=%s",
        prompt_type, len(system_prompt), len(user_prompt), llm_opts,
    )

    initial_event: dict | None = None
    if debug_sink is not None:
        hyde_used = bool(debug_sink.get("hyde_used"))
        vector_used = hyde_used or debug_sink.get("retrieval_strategy") == "vector_hyde"
        # Token counts are approximate (4 chars ≈ 1 token) — good enough to spot when a
        # prompt is near the context window without pulling in a real tokeniser.
        sys_tokens = tokens(system_prompt)
        user_tokens = tokens(user_prompt)
        initial_event = {
            **debug_sink,
            "prompt_type": prompt_type,
            "language": req.language,
            "user_prompt": user_prompt,
            "system_prompt": system_prompt,
            "models": {
                "final_answer": settings.CHAT_MODEL,
                "hyde": hyde_model() if hyde_used else None,
                "embedding": settings.EMBED_MODEL if vector_used else None,
            },
            "llm_opts": llm_opts,
            "publications_found": len(debug_sink.get("publications", []) or []),
            "token_counts": {
                "system_prompt": sys_tokens,
                "user_prompt": user_tokens,
                "total_input": sys_tokens + user_tokens,
                "context_window": settings.CHAT_CONTEXT_WINDOW,
                "reply_budget": settings.CHAT_MAX_TOKENS,
            },
        }

    # stream_two_phase returns a StreamingResponse immediately; FastAPI drives the async generator.
    # The two-phase wrapper streams the full answer, then a short language-matched summary;
    # extra_options/initial_event apply to the first phase (the summary phase has its own caps).
    return service.stream_two_phase(
        system_prompt,
        user_prompt,
        req.language,
        extra_options=llm_opts,
        initial_event=initial_event,
    )
