# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the F-series steps (F1-F3)."""

from __future__ import annotations

import pytest

from app.pipelines.constants import SUMMARY_MAX_TOKENS
from app.pipelines.steps.f_llm import (
    SelectLlmSamplingOptions,
    SelectSystemPromptForPipelineKind,
    StreamTwoPhaseLlmResponse,
)
from app.prompts import (
    PIPELINE_LLM_OPTS,
    SUMMARY_SYSTEM_PROMPT_DEFAULT,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_RANKED,
    PipelineName,
)
from tests.unit.pipelines.conftest import collect_stream_text, sse_response


class TestF1SelectSystemPromptForPipelineKind:
    @pytest.mark.asyncio
    async def test_synthesis_returns_full_prompt(self):
        result = await SelectSystemPromptForPipelineKind().run("synthesis")
        assert result == SYSTEM_PROMPT

    @pytest.mark.asyncio
    async def test_ranked_list_returns_lean_prompt(self):
        result = await SelectSystemPromptForPipelineKind().run("ranked_list")
        assert result == SYSTEM_PROMPT_RANKED

    @pytest.mark.asyncio
    async def test_unknown_kind_raises(self):
        with pytest.raises(ValueError):
            await SelectSystemPromptForPipelineKind().run("unknown")  # type: ignore[arg-type]


class TestF2SelectLlmSamplingOptions:
    @pytest.mark.asyncio
    async def test_returns_preset_for_known_pipeline(self):
        result = await SelectLlmSamplingOptions().run(PipelineName.laymanSummary)
        assert result == PIPELINE_LLM_OPTS[PipelineName.laymanSummary]

    @pytest.mark.asyncio
    async def test_returned_dict_is_a_copy(self):
        result = await SelectLlmSamplingOptions().run(PipelineName.laymanSummary)
        # Mutating the returned dict must not contaminate the shared constant.
        result["temperature"] = 99.0
        original = PIPELINE_LLM_OPTS[PipelineName.laymanSummary]
        assert original.get("temperature") != 99.0


class TestF3StreamTwoPhaseLlmResponse:
    @pytest.mark.asyncio
    async def test_streams_tokens_and_summary(self, mock_ai_service):
        # Two fake streams: phase 1 produces "hello", phase 2 produces "bullet".
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"token": "hello"}),
            sse_response({"token": "bullet"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        stream = await step.run(
            system_prompt="SYS",
            user_prompt="USER",
            language="en",
            llm_options={"temperature": 0.0},
        )
        body = await collect_stream_text(stream)
        assert "hello" in body
        assert "bullet" in body
        assert "phase_change" in body
        assert "[DONE]" in body

    @pytest.mark.asyncio
    async def test_summary_uses_condensed_system_prompt(self, mock_ai_service):
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"token": "answer"}),
            sse_response({"token": "summary"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        stream = await step.run(system_prompt="FULL", user_prompt="user", language="en")
        await collect_stream_text(stream)
        first_payload = mock_ai_service.streaming_chat.call_args_list[0].args[0]
        second_payload = mock_ai_service.streaming_chat.call_args_list[1].args[0]
        assert first_payload["messages"][0]["content"] == "FULL"
        assert second_payload["messages"][0]["content"] == SUMMARY_SYSTEM_PROMPT_DEFAULT
        assert second_payload["options"]["num_predict"] == SUMMARY_MAX_TOKENS

    @pytest.mark.asyncio
    async def test_summary_phase_uses_custom_system_prompt_when_passed(self, mock_ai_service):
        """Phase 2 must use the caller-supplied summary system string when provided."""
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"token": "answer"}),
            sse_response({"token": "x"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        custom = "CUSTOM_SUMMARY_SYSTEM_FOR_TEST"
        stream = await step.run(
            system_prompt="FULL",
            user_prompt="user",
            language="en",
            summary_system_prompt=custom,
        )
        await collect_stream_text(stream)
        second_payload = mock_ai_service.streaming_chat.call_args_list[1].args[0]
        assert second_payload["messages"][0]["content"] == custom

    @pytest.mark.asyncio
    async def test_error_frame_short_circuits_stream(self, mock_ai_service):
        # When phase 1 yields an error frame, no summary call should be made.
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"error": "AI down"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        stream = await step.run(system_prompt="S", user_prompt="U", language="en")
        body = await collect_stream_text(stream)
        assert "AI down" in body
        # Summary phase must NOT execute when phase 1 errored.
        assert mock_ai_service.streaming_chat.call_count == 1

    @pytest.mark.asyncio
    async def test_include_summary_false_skips_phase_two(self, mock_ai_service):
        # Only phase 1 should run when the caller opts out of the extra summary.
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"token": "answer"}),
            # Second payload is registered defensively — if phase 2 unexpectedly
            # ran the test would still see meaningful output; the count assert
            # below catches the regression instead.
            sse_response({"token": "should-not-appear"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        stream = await step.run(
            system_prompt="SYS",
            user_prompt="USER",
            language="en",
            include_summary=False,
        )
        body = await collect_stream_text(stream)
        assert "answer" in body
        # The phase_change frame is what flips the frontend into the summary
        # state — its absence is what keeps the summary box hidden.
        assert "phase_change" not in body
        assert "should-not-appear" not in body
        assert "[DONE]" in body
        assert mock_ai_service.streaming_chat.call_count == 1

    @pytest.mark.asyncio
    async def test_include_summary_true_is_default(self, mock_ai_service):
        # Default behaviour must keep the two-phase contract for pipelines that
        # have not opted out via `PIPELINE_INCLUDE_SUMMARY`.
        mock_ai_service.streaming_chat.side_effect = [
            sse_response({"token": "answer"}),
            sse_response({"token": "summary"}),
        ]
        step = StreamTwoPhaseLlmResponse(mock_ai_service)
        stream = await step.run(system_prompt="SYS", user_prompt="USER", language="en")
        body = await collect_stream_text(stream)
        assert "phase_change" in body
        assert "summary" in body
        assert mock_ai_service.streaming_chat.call_count == 2
