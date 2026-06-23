# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.responses import StreamingResponse

from app.utils.streaming import (
    TFFT_BUDGET_MS,
    iter_sse_payloads,
    stream_llm_response,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _collect(async_iter):
    """Drain an async iterator into a list."""
    return [item async for item in async_iter]


async def _body_from(response: StreamingResponse) -> list[str]:
    """Collect all SSE frames from a StreamingResponse."""
    return [chunk async for chunk in response.body_iterator]


def _ollama_line(content: str = "", done: bool = False) -> str:
    """Build a single Ollama-style JSON line."""
    return json.dumps({"message": {"content": content}, "done": done})


def _make_payload():
    return {
        "model": "test-model",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": True,
        "options": {},
    }


class _FakeStreamCtx:
    """Async context manager that simulates httpx client.stream()."""

    def __init__(self, lines):
        self._lines = lines

    async def __aenter__(self):
        resp = AsyncMock()
        resp.raise_for_status = lambda: None

        async def _aiter_lines():
            for line in self._lines:
                yield line

        resp.aiter_lines = _aiter_lines
        return resp

    async def __aexit__(self, *args):
        return False


def _fake_client(*lines: str):
    """Return a mock client whose .stream() returns a fake async context manager."""
    from unittest.mock import MagicMock

    client = MagicMock()
    client.stream.return_value = _FakeStreamCtx(lines)
    return client


def _error_client(exc: Exception):
    """Return a mock client whose .stream() context raises *exc* on __aenter__."""

    class _Raise:
        async def __aenter__(self):
            raise exc

        async def __aexit__(self, *args):
            return False

    from unittest.mock import MagicMock

    client = MagicMock()
    client.stream.return_value = _Raise()
    return client


# ---------------------------------------------------------------------------
# iter_sse_payloads
# ---------------------------------------------------------------------------

class TestIterSsePayloads:
    @pytest.mark.asyncio
    async def test_multiple_events(self):
        raw = "data: hello\n\ndata: world\n\n"

        async def gen():
            yield raw

        stream = StreamingResponse(gen())
        payloads = await _collect(iter_sse_payloads(stream))
        assert payloads == ["hello", "world"]

    @pytest.mark.asyncio
    async def test_bytes_chunks_decoded(self):
        async def gen():
            yield b"data: from-bytes\n\n"

        stream = StreamingResponse(gen())
        payloads = await _collect(iter_sse_payloads(stream))
        assert payloads == ["from-bytes"]

    @pytest.mark.asyncio
    async def test_trailing_buffer_without_double_newline(self):
        async def gen():
            yield "data: first\n\ndata: trailing"

        stream = StreamingResponse(gen())
        payloads = await _collect(iter_sse_payloads(stream))
        assert payloads == ["first", "trailing"]

    @pytest.mark.asyncio
    async def test_skips_non_data_lines(self):
        raw = "event: ping\nid: 42\ndata: keep-me\n\n"

        async def gen():
            yield raw

        stream = StreamingResponse(gen())
        payloads = await _collect(iter_sse_payloads(stream))
        assert payloads == ["keep-me"]

    @pytest.mark.asyncio
    async def test_split_across_chunks(self):
        async def gen():
            yield "data: sp"
            yield "lit\n\ndata: ok\n\n"

        stream = StreamingResponse(gen())
        payloads = await _collect(iter_sse_payloads(stream))
        assert payloads == ["split", "ok"]


# ---------------------------------------------------------------------------
# stream_llm_response
# ---------------------------------------------------------------------------

class TestStreamLlmResponse:
    @pytest.mark.asyncio
    async def test_emits_debug_initial_event(self):
        client = _fake_client(_ollama_line(done=True))
        resp = stream_llm_response(client, _make_payload(), initial_event={"mode": "debug"})
        frames = await _body_from(resp)

        assert any('"debug"' in f and '"mode"' in f for f in frames)

    @pytest.mark.asyncio
    async def test_emits_sources_event(self):
        client = _fake_client(_ollama_line(done=True))
        sources = [{"n": 1, "title": "Paper A"}]
        resp = stream_llm_response(client, _make_payload(), sources_event=sources)
        frames = await _body_from(resp)

        assert any('"sources"' in f for f in frames)

    @pytest.mark.asyncio
    async def test_emits_entity_mentions_event(self):
        client = _fake_client(_ollama_line(done=True))
        mentions = [{"name": "Alice"}]
        resp = stream_llm_response(client, _make_payload(), entity_mentions_event=mentions)
        frames = await _body_from(resp)

        assert any('"entity_mentions"' in f for f in frames)

    @pytest.mark.asyncio
    async def test_streams_tokens(self):
        client = _fake_client(
            _ollama_line("Hello"),
            _ollama_line(" world"),
            _ollama_line(done=True),
        )
        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        tokens = [
            json.loads(f.removeprefix("data: ").strip())["token"]
            for f in frames
            if f.startswith("data: {") and "token" in f
        ]
        assert tokens == ["Hello", " world"]

    @pytest.mark.asyncio
    async def test_emits_done_sentinel(self):
        client = _fake_client(_ollama_line("x", done=True))
        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        assert "data: [DONE]\n\n" in frames

    @pytest.mark.asyncio
    async def test_skips_malformed_json_lines(self):
        client = _fake_client("NOT VALID JSON", _ollama_line("ok"), _ollama_line(done=True))
        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        tokens = [f for f in frames if "token" in f]
        assert len(tokens) == 1
        assert "ok" in tokens[0]

    @pytest.mark.asyncio
    async def test_skips_empty_lines(self):
        client = _fake_client("", _ollama_line("hi"), "", _ollama_line(done=True))
        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        tokens = [f for f in frames if "token" in f]
        assert len(tokens) == 1

    @pytest.mark.asyncio
    async def test_http_error_yields_error_event_and_done(self):
        mock_resp = AsyncMock()
        mock_resp.status_code = 502
        err = httpx.HTTPStatusError("bad gateway", request=AsyncMock(), response=mock_resp)
        client = _error_client(err)

        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        error_frames = [f for f in frames if "error" in f]
        assert len(error_frames) == 1
        assert "AI service unavailable" in error_frames[0]
        assert "data: [DONE]\n\n" in frames

    @pytest.mark.asyncio
    async def test_request_error_yields_error_event_and_done(self):
        err = httpx.RequestError("timeout", request=AsyncMock())
        client = _error_client(err)

        resp = stream_llm_response(client, _make_payload())
        frames = await _body_from(resp)

        error_frames = [f for f in frames if "error" in f]
        assert len(error_frames) == 1
        assert "data: [DONE]\n\n" in frames

    @pytest.mark.asyncio
    async def test_tfft_warning_logged(self, caplog):
        client = _fake_client(_ollama_line("tok"), _ollama_line(done=True))

        fake_start = 1000.0
        fake_now = fake_start + (TFFT_BUDGET_MS / 1000.0) + 5.0

        with patch("app.utils.streaming.time.perf_counter", return_value=fake_now):
            resp = stream_llm_response(
                client, _make_payload(), request_start=fake_start
            )
            with caplog.at_level("WARNING", logger="app.utils.streaming"):
                await _body_from(resp)

        assert any("TFFT budget exceeded" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_tfft_info_logged_when_rag_timing_on(self, caplog):
        client = _fake_client(_ollama_line("tok"), _ollama_line(done=True))

        fake_start = 0.0
        fake_now = 0.5

        with (
            patch("app.utils.streaming.time.perf_counter", return_value=fake_now),
            patch("app.utils.streaming.settings.RAG_TIMING", True),
        ):
            resp = stream_llm_response(
                client, _make_payload(), request_start=fake_start
            )
            with caplog.at_level("INFO", logger="app.utils.streaming"):
                await _body_from(resp)

        assert any("rag_timing" in r.message and "tfft_ms" in r.message for r in caplog.records)

    def test_response_headers(self):
        client = _fake_client(_ollama_line(done=True))
        resp = stream_llm_response(client, _make_payload())

        assert resp.media_type == "text/event-stream"
        assert resp.headers["X-Accel-Buffering"] == "no"
        assert resp.headers["Cache-Control"] == "no-cache"
