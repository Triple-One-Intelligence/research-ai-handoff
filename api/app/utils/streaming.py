# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import json
import logging
from typing import AsyncIterator

import httpx
from fastapi.responses import StreamingResponse

from app.config import settings
from app.schemas.ai import LLMPayload

log = logging.getLogger(__name__)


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
# Long-form pipeline responses (e.g. executive summaries) can take over a minute.
def stream_llm_response(
    client: httpx.AsyncClient,
    payload: LLMPayload,
    initial_event: dict | None = None,
) -> StreamingResponse:
    """Stream the LLM response as SSE.

    When `initial_event` is provided it is emitted as a single SSE frame under the key
    `debug` before the token stream begins. The frontend reads this to populate its debug
    panel while still consuming the subsequent token events from the same stream.
    """
    url = f"{settings.AI_SERVICE_URL}/api/chat"

    async def generate():
        if initial_event is not None:
            yield f"data: {json.dumps({'debug': initial_event})}\n\n"
        try:
            async with client.stream("POST", url, json=payload, timeout=300.0) as resp:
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
                    token = chunk.get("message", {}).get("content", "")
                    if token:
                        yield f"data: {json.dumps({'token': token})}\n\n"
                    if chunk.get("done"):
                        yield "data: [DONE]\n\n"
        except (httpx.RequestError, httpx.HTTPStatusError) as e:
            # Surface the error to the client as a structured SSE event so the frontend
            # can display a meaningful message rather than a silent connection drop.
            log.exception("LLM request failed: %s", e)
            yield f"data: {json.dumps({'error': 'AI service unavailable'})}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
