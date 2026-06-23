# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import json
import logging
import time
from typing import AsyncIterator

import httpx
from fastapi.responses import StreamingResponse

from app.config import settings
from app.schemas.ai import LLMPayload

log = logging.getLogger(__name__)

# Ceiling on acceptable time-to-first-token for a pipeline response. Anything above this
# is a user-visible stall; logged as a warning so the SLO breach is visible in ops logs
# without needing a separate metric system. Exposed as a module constant so tests and
# tuning PRs can reference it by name.
TFFT_BUDGET_MS = 20_000


async def iter_sse_payloads(stream: StreamingResponse) -> AsyncIterator[str]:
    """Yield `data:` payloads from an SSE StreamingResponse body iterator."""
    body_iterator = stream.body_iterator
    buffer = ""

    async for chunk in body_iterator:
        text = chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk
        buffer += text

        while "\n\n" in buffer:
            event, buffer = buffer.split("\n\n", 1)
            for line in event.splitlines():
                if line.startswith("data: "):
                    yield line[6:]

    if buffer.startswith("data: "):
        yield buffer[6:]


# Streams the Ollama /api/chat response to the browser using Server-Sent Events (SSE).
#
# SSE wire format: each event is a line starting with "data: " and terminated by two newlines.
# The browser's EventSource API reassembles these into discrete message events.
# [DONE] is the sentinel that tells the client the stream has ended.
#
# X-Accel-Buffering: no prevents Nginx/Caddy from accumulating the stream before forwarding —
# without it the client would receive nothing until the full response is buffered server-side,
# defeating the purpose of streaming.
#
# The 300-second timeout covers the full stream duration, not just the time to first byte.
async def _evict_other_chat_models(client: httpx.AsyncClient, keep: str) -> None:
    """Keep only the requested chat model resident on the GPU among chat models.

    The HyDE and embedding models are pinned (keep_alive=-1) and never touched here. Any *other*
    chat model still loaded is unloaded so the requested model `keep` takes its place on the GPU
    instead of overflowing to CPU. Requesting the same model again is a no-op (it stays warm).
    """
    if not keep:
        return
    base = settings.AI_SERVICE_URL
    embed_base = settings.EMBED_MODEL.split(":")[0]
    hyde = settings.HYDE_MODEL
    try:
        resp = await client.get(f"{base}/api/ps", timeout=5.0)
        loaded = [m.get("name", "") for m in resp.json().get("models", [])]
    except Exception:
        return  # /api/ps unavailable — let Ollama's own scheduler decide.
    for name in loaded:
        if not name or name == keep:
            continue
        # Protect the embedding and HyDE models — they must stay resident.
        if name.split(":")[0] == embed_base or (hyde and name == hyde):
            continue
        try:
            # keep_alive=0 unloads an already-loaded model from VRAM immediately.
            await client.post(f"{base}/api/generate", json={"model": name, "keep_alive": 0}, timeout=10.0)
            log.info("evicted chat model %s to free the GPU for %s", name, keep)
        except Exception:
            log.debug("failed to evict chat model %s", name, exc_info=True)


# Long-form pipeline responses (e.g. narrative summaries) can take over a minute.
def stream_llm_response(
    client: httpx.AsyncClient,
    payload: LLMPayload,
    initial_event: dict | None = None,
    sources_event: list[dict] | None = None,
    entity_mentions_event: list[dict] | None = None,
    request_start: float | None = None,
) -> StreamingResponse:
    """Stream the LLM response as SSE.

    When `initial_event` is provided it is emitted as a single SSE frame under the key
    `debug` before the token stream begins. The frontend reads this to populate its debug
    panel while still consuming the subsequent token events from the same stream.

    When `sources_event` is provided it is emitted as a separate SSE frame under the key
    `sources` before tokens. The frontend uses this to render the references box even when
    the LLM forgets to append a trailing `**Sources**` block. Each entry is a dict with
    `n` (1-based index matching the inline citations) and at minimum a `title`.

    When `entity_mentions_event` is provided it is emitted as `entity_mentions` before tokens
    so the UI can turn ranked person names into in-app links without relying on debug mode.

    When `request_start` (a `time.perf_counter()` snapshot taken at the handler entry) is
    provided, the first token triggers a time-to-first-token measurement: the value is
    emitted via `rag_timing` when `settings.RAG_TIMING` is on, and always emits a
    `log.warning` if it exceeds `TFFT_BUDGET_MS` — the SLO breach log is unconditional
    so ops sees stalls even when profiling is off.
    """
    url = f"{settings.AI_SERVICE_URL}/api/chat"

    async def generate():
        if initial_event is not None:
            yield f"data: {json.dumps({'debug': initial_event})}\n\n"
        if sources_event:
            yield f"data: {json.dumps({'sources': sources_event})}\n\n"
        if entity_mentions_event:
            yield f"data: {json.dumps({'entity_mentions': entity_mentions_event})}\n\n"
        # Tracks whether we've already stamped TFFT for this stream. Set exactly once so
        # slow mid-stream pauses don't retrigger the measurement.
        tfft_captured = False
        # Ollama answers 404 on /api/chat when the requested model isn't pulled. The model
        # name can come from the client (a stale browser preference may name a model that
        # has since been removed), so a bad name must degrade to the server default rather
        # than making every prompt fail.
        requested = payload.get("model") or settings.CHAT_MODEL
        models_to_try = [requested]
        if requested != settings.CHAT_MODEL:
            models_to_try.append(settings.CHAT_MODEL)
        for attempt, model_name in enumerate(models_to_try):
            attempt_payload: LLMPayload = {**payload, "model": model_name}  # type: ignore[typeddict-item]
            # Free the GPU of any other chat model so this one loads on-GPU (HyDE/embed stay pinned).
            await _evict_other_chat_models(client, model_name)
            try:
                async with client.stream("POST", url, json=attempt_payload, timeout=300.0) as resp:
                    if resp.status_code == 404 and attempt + 1 < len(models_to_try):
                        log.warning(
                            "chat model %r not found in Ollama; falling back to default %r",
                            model_name, settings.CHAT_MODEL,
                        )
                        continue
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            # Malformed lines are silently skipped — they should not occur
                            # in normal Ollama output but the stream must not crash if they do.
                            continue
                        # Reasoning models stream chain-of-thought here (only when think=True);
                        # forward it as a separate frame so the client can show it in a
                        # collapsible panel without mixing it into the grounded answer.
                        reasoning = chunk.get("message", {}).get("thinking", "")
                        if reasoning:
                            yield f"data: {json.dumps({'thinking': reasoning})}\n\n"
                        token = chunk.get("message", {}).get("content", "")
                        if token:
                            if not tfft_captured and request_start is not None:
                                tfft_ms = (time.perf_counter() - request_start) * 1000.0
                                tfft_captured = True
                                if settings.RAG_TIMING:
                                    log.info("rag_timing phase=pipeline tfft_ms=%.1f", tfft_ms)
                                if tfft_ms > TFFT_BUDGET_MS:
                                    log.warning(
                                        "TFFT budget exceeded: %.0f ms > %d ms — chat model likely cold-loading",
                                        tfft_ms, TFFT_BUDGET_MS,
                                    )
                            yield f"data: {json.dumps({'token': token})}\n\n"
                        if chunk.get("done"):
                            yield "data: [DONE]\n\n"
                return
            except (httpx.RequestError, httpx.HTTPStatusError) as e:
                # Surface the error to the client as a structured SSE event so the frontend
                # can display a meaningful message rather than a silent connection drop.
                log.exception("LLM request failed: %s", e)
                yield f"data: {json.dumps({'error': 'AI service unavailable'})}\n\n"
                yield "data: [DONE]\n\n"
                return

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
