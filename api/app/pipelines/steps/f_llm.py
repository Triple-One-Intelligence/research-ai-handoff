# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""F-series steps (F1–F3): choose prompts and model options, then stream the answer.

F1 picks synthesis vs ranked-list system text. F2 copies per-pipeline temperature
and related knobs. F3 opens the streaming connection and emits tokens (plus optional
summary phase) in the shape the frontend already expects.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.responses import StreamingResponse

from app.pipelines.base import PipelineKind, PipelineStep, SyncPipelineStep
from app.pipelines.constants import SUMMARY_MAX_TOKENS
from app.prompts import (
    PIPELINE_LLM_OPTS,
    SUMMARY_SYSTEM_PROMPT_DEFAULT,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_RANKED,
    PipelineName,
)
from app.services.ai import AIService, build_llm_payload
from app.utils.streaming import iter_sse_payloads

class SelectSystemPromptForPipelineKind(SyncPipelineStep):
    """F1 — selectSystemPromptForPipelineKind.

    Returns the appropriate system prompt: the full `SYSTEM_PROMPT` (with
    citation rules and document blocks) for synthesis pipelines, or the lean
    `SYSTEM_PROMPT_RANKED` for ranked-list pipelines.
    """

    code = "F1"
    name = "selectSystemPromptForPipelineKind"

    def _run(self, pipeline_kind: PipelineKind) -> str:
        if pipeline_kind == "synthesis":
            return SYSTEM_PROMPT
        if pipeline_kind == "ranked_list":
            return SYSTEM_PROMPT_RANKED
        raise ValueError(f"Unknown pipeline kind: {pipeline_kind!r}")


class SelectLlmSamplingOptions(SyncPipelineStep):
    """F2 — selectLlmSamplingOptions.

    Looks up the per-pipeline `LLMOptions` preset from `PIPELINE_LLM_OPTS`.
    Returns an independent dict each time so callers may safely mutate it.
    """

    code = "F2"
    name = "selectLlmSamplingOptions"

    def _run(self, pipeline_name: PipelineName) -> dict[str, Any]:
        # Copy guards against accidental mutation propagating into the shared
        # constant dict in `app.prompts`.
        return dict(PIPELINE_LLM_OPTS[pipeline_name])


class StreamTwoPhaseLlmResponse(PipelineStep):
    """F3 — streamTwoPhaseLlmResponse.

    Streams the full pipeline answer first; once the model is done, optionally
    streams a short preview (Markdown bullets) in the same language. Preserves the
    exact SSE framing of the historical two-phase streamer so the frontend contract stays stable.
    The second phase is gated by the per-call `include_summary` flag. When it
    is False, the step emits the full answer only — no `phase_change` frame
    and no summary tokens — which keeps the frontend's summary box hidden. 
    Callers resolve the flag from
    `PIPELINE_INCLUDE_SUMMARY` so each pipeline can opt in or out in code.
    Optional `summary_system_prompt` selects the phase-2 system instructions
    (e.g. narrative vs default takeaway bullets); when omitted, the default bullet prompt applies.
    """

    code = "F3"
    name = "streamTwoPhaseLlmResponse"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        language: str = "en",
        llm_options: dict[str, Any] | None = None,
        initial_event: dict | None = None,
        sources_event: list[dict] | None = None,
        entity_mentions_event: list[dict] | None = None,
        request_start: float | None = None,
        include_summary: bool = True,
        summary_system_prompt: str | None = None,
        model: str | None = None,
        think: bool = False,
    ) -> StreamingResponse:
        # `language` is reserved for future language-tagged summaries; the second
        # phase currently uses a language-agnostic prompt. The parameter remains
        # on the signature so callers match the streaming entrypoint contract.
        del language

        # Phase-2 system text: callers pass pipeline-specific text from `summary_system_prompt_for`;
        # tests and ad-hoc callers omit it and get the default takeaway-bullet prompt.
        phase2_system = (
            summary_system_prompt
            if summary_system_prompt is not None
            else SUMMARY_SYSTEM_PROMPT_DEFAULT
        )

        ai = self.ai
        first_payload = build_llm_payload(
            system_prompt, user_prompt, extra_options=llm_options, model=model, think=think
        )

        async def generate():
            # --- Phase 1: full answer ---------------------------------------
            # Tokens are only collected when phase 2 will actually run; for
            # summary-disabled pipelines we avoid the extra string buffer.
            full_tokens: list[str] = []
            full_stream = ai.streaming_chat(
                first_payload,
                initial_event=initial_event,
                sources_event=sources_event,
                entity_mentions_event=entity_mentions_event,
                request_start=request_start,
            )
            async for payload in iter_sse_payloads(full_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    # Malformed lines shouldn't happen but must not kill the stream.
                    continue
                if data.get("error"):
                    # Surface the error frame, then close cleanly so the client
                    # receives a single, observable [DONE] sentinel.
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                token = data.get("token")
                if token:
                    if include_summary:
                        full_tokens.append(token)
                    yield f"data: {json.dumps({'token': token})}\n\n"
                else:
                    # Pass-through for non-token payloads (e.g. debug, sources).
                    yield f"data: {json.dumps(data)}\n\n"

            # Short-circuit when the caller opted out of the bullet summary —
            # no phase change frame so the frontend keeps `phase === 'full'`
            # and never renders the summary box.
            if not include_summary:
                yield "data: [DONE]\n\n"
                return

            yield f"data: {json.dumps({'phase_change': True})}\n\n"

            # --- Phase 2: bullet summary ------------------------------------
            # Use the SAME answer model as phase 1 so a user-selected model doesn't trigger a
            # mid-response swap back to the default (which would evict and reload on the GPU).
            summary_stream = ai.streaming_chat(
                build_llm_payload(
                    phase2_system,
                    "".join(full_tokens),
                    num_predict=SUMMARY_MAX_TOKENS,
                    model=model,
                )
            )
            async for payload in iter_sse_payloads(summary_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if data.get("error"):
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                token = data.get("token")
                if token:
                    yield f"data: {json.dumps({'token': token})}\n\n"

            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
