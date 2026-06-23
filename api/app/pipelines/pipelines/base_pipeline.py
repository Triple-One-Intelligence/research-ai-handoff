# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Default ``Pipeline`` implementation: shared LLM wiring (F1, F2, F3).

Subclasses only implement ``build_user_prompt``. This base class picks the
system prompt, picks sampling options, builds optional debug JSON, and streams the
main answer plus an optional short bullet summary in a second phase.
"""

from __future__ import annotations

import time
from typing import ClassVar

from fastapi.responses import StreamingResponse

from app.config import settings
from app.pipelines.base import Pipeline, PipelineKind, PipelineRunState
from app.pipelines.pipeline_debug import debug_embedding_model_eligible, debug_models_payload
from app.pipelines.steps.f_llm import (
    SelectLlmSamplingOptions,
    SelectSystemPromptForPipelineKind,
    StreamTwoPhaseLlmResponse,
)
from app.prompts import (
    PipelineName,
    pipeline_default_thinking,
    pipeline_includes_summary,
    summary_system_prompt_for,
)
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository
from app.schemas.ai import PipelineRequest
from app.services.ai import AIService, supports_thinking
from app.utils.budget import tokens


class BasePipeline(Pipeline):
    """Most pipelines inherit this: it connects ``build_user_prompt`` to streaming.

    Set ``name`` (which product) and ``kind`` (narrative vs ranked list). Fill
    ``state.sources`` / ``state.debug`` / ``state.entity_mentions`` while building
    the prompt so the SSE frames match what the model sees.
    """

    # Subclasses must override both attributes.
    name: ClassVar[PipelineName]
    kind: ClassVar[PipelineKind]

    def __init__(
        self,
        connections: ConnectionsRepository,
        publications: PublicationsRepository,
        ai: AIService,
    ):
        # Shared repos / service across every step the subclass instantiates.
        # Kept as public attributes so subclasses construct their own step
        # graphs without re-receiving the dependencies in their `__init__`.
        self.connections = connections
        self.publications = publications
        self.ai = ai
        # F-steps are pipeline-agnostic so we hold them on the base for reuse.
        self.system_prompt_step = SelectSystemPromptForPipelineKind()
        self.options_step = SelectLlmSamplingOptions()
        self.stream_step = StreamTwoPhaseLlmResponse(ai)

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        raise NotImplementedError

    async def _stream(
        self,
        req: PipelineRequest,
        user_prompt: str,
        state: PipelineRunState,
    ) -> StreamingResponse:
        # F1 + F2 are synchronous wrappers but kept awaitable for uniformity.
        system_prompt = await self.system_prompt_step.run(self.kind)
        llm_options = await self.options_step.run(self.name)
        sources_event = self._build_sources_event(state)
        initial_event = self._build_initial_event(req, user_prompt, system_prompt, llm_options, state)
        # The per-pipeline summary toggle lives in `PIPELINE_INCLUDE_SUMMARY`
        # so each prompt can opt the second-phase bullet summary in or out
        # without changing pipeline code — see `app.prompts`.
        include_summary = pipeline_includes_summary(self.name)
        # Phase-2 preview: narrative pipelines use researcher-centric bullets; others use short takeaways.
        summary_prompt = summary_system_prompt_for(self.name, entity_type=req.entity.type)
        # Thinking: an explicit request value (demo-mode toggle) wins; otherwise the
        # per-pipeline server policy applies, guarded by the model's capability so a
        # non-reasoning override (e.g. command-r) is never sent `think=true`.
        think = req.think
        if think is None:
            # Demo testers send an explicit toggle value; everywhere else `think`
            # arrives unset. Real (non-demo) client deployments never think —
            # thinking stays off when demo is off — so the per-pipeline server
            # policy only applies on the demo install when no toggle was sent.
            think = (
                settings.DEMO_MODE
                and pipeline_default_thinking(self.name)
                and supports_thinking(req.model or settings.CHAT_MODEL)
            )
        # F3 returns immediately; FastAPI drives the async generator inside.
        return await self.stream_step.run(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            language=req.language,
            llm_options=llm_options,
            initial_event=initial_event,
            sources_event=sources_event or None,
            entity_mentions_event=list(state.entity_mentions) if state.entity_mentions else None,
            request_start=state.request_start,
            include_summary=include_summary,
            summary_system_prompt=summary_prompt,
            model=req.model,
            think=think,
        )

    def _build_sources_event(self, state: PipelineRunState) -> list[dict]:
        """Compose the `sources` SSE payload from `state.sources`.

        Numbering matches the `Document [N]` index a pipeline produced when it
        rendered the user prompt — the LLM cites those indices inline, and the
        frontend uses this list to resolve them.
        """
        return [
            {
                "n": i + 1,
                "title": (src.get("title") or "").strip() or None,
                "doi": src.get("doi"),
                "year": src.get("year"),
            }
            for i, src in enumerate(state.sources)
        ]

    def _build_initial_event(
        self,
        req: PipelineRequest,
        user_prompt: str,
        system_prompt: str,
        llm_options: dict,
        state: PipelineRunState,
    ) -> dict | None:
        """Compose the optional `debug` SSE payload when PIPELINE_DEBUG is on."""
        if not settings.PIPELINE_DEBUG:
            return None
        # Pull state.debug keys the legacy debug panel knows about.
        hyde_used = bool(state.debug.get("hyde_used"))
        # Honest HyDE chip: most pipelines never use HyDE by design, which is
        # "not applicable" (grey in the panel), not "skipped" (red). Only a
        # vector_hyde-capable path that didn't run HyDE counts as skipped.
        if not hyde_used and not state.debug.get("hyde_reason"):
            strategy = str(state.debug.get("retrieval_strategy") or "")
            if strategy.startswith("vector"):
                state.debug["hyde_reason"] = (
                    f"not applicable: {strategy} embeds the topic text directly; "
                    "a hypothetical document adds nothing")
            else:
                state.debug["hyde_reason"] = (
                    "not applicable: this pipeline retrieves from the graph, "
                    "no vector search involved")
        # Total context-build duration: request arrival -> debug compose (just
        # before the answer stream starts). Graph-only pipelines record no
        # per-stage timings, so without this the panel's Timings section never
        # rendered for them at all.
        if state.request_start is not None:
            timings = state.debug.setdefault("timings", {})
            timings.setdefault(
                "context_build_total_ms",
                round((time.perf_counter() - state.request_start) * 1000.0, 1))
        # The panel's "Retrieved publications" section listed nothing unless a
        # step explicitly stored the pool; the numbered sources are the same
        # documents, so they are the natural fallback.
        if "publications" not in state.debug and state.sources:
            state.debug["publications"] = state.sources[:50]
        embedding_eligible = debug_embedding_model_eligible(state.debug)
        sys_tokens = tokens(system_prompt)
        user_tokens = tokens(user_prompt)
        return {
            **state.debug,
            "prompt_type": str(self.name),
            "language": req.language,
            "entity": {"id": req.entity.id, "type": str(req.entity.type),
                       "label": req.entity.label},
            "year_filter": {"from": req.publication_year_from,
                            "to": req.publication_year_to},
            "topic": state.debug.get("topic", req.topic),
            "user_prompt": user_prompt,
            "system_prompt": system_prompt,
            "models": debug_models_payload(hyde_used=hyde_used, embedding_eligible=embedding_eligible),
            "llm_opts": llm_options,
            "publications_found": len(state.sources),
            "token_counts": {
                "system_prompt": sys_tokens,
                "user_prompt": user_tokens,
                "total_input": sys_tokens + user_tokens,
                "context_window": settings.CHAT_CONTEXT_WINDOW,
                "reply_budget": settings.CHAT_MAX_TOKENS,
            },
        }
