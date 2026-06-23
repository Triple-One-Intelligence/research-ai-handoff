# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the E-series steps (E1-E3)."""

from __future__ import annotations

import pytest

from app.pipelines.steps.e_prompt import (
    AnnotateListPipelineInstructions,
    AppendTopicClauseToInstruction,
    BuildPipelineUserPrompt,
    no_publication_documents_instruction_layman_summary,
    topic_vector_empty_instruction_layman_summary,
)
from tests.unit.pipelines.conftest import make_entity


class TestLaymanInstructionFragments:
    def test_no_publication_documents_instruction(self):
        text = no_publication_documents_instruction_layman_summary(entity_type="person")
        assert "No publication documents are in context" in text
        assert "do not use [N] citations" in text

    def test_topic_vector_empty_instruction(self):
        text = topic_vector_empty_instruction_layman_summary(
            "quantum", entity_type="organization"
        )
        assert "No publications matching the topic 'quantum'" in text
        assert "organisation" in text


class TestE1BuildPipelineUserPrompt:
    @pytest.mark.asyncio
    async def test_includes_entity_and_instruction(self):
        result = await BuildPipelineUserPrompt().run(
            entity=make_entity(),
            pipeline_instruction="Summarise.",
        )
        assert make_entity().context_text() in result
        assert "Summarise." in result

    @pytest.mark.asyncio
    async def test_language_section_uses_english_by_default(self):
        result = await BuildPipelineUserPrompt().run(
            entity=make_entity(), pipeline_instruction="X"
        )
        assert "english" in result.lower()

    @pytest.mark.asyncio
    async def test_language_section_uses_dutch_when_nl(self):
        result = await BuildPipelineUserPrompt().run(
            entity=make_entity(), pipeline_instruction="X", language="nl"
        )
        assert "dutch" in result.lower()

    @pytest.mark.asyncio
    async def test_filters_empty_sections(self):
        result = await BuildPipelineUserPrompt().run(
            entity=make_entity(),
            pipeline_instruction="instr",
            sections=["graph data", "", None, "docs"],  # type: ignore[list-item]
        )
        assert "graph data" in result
        assert "docs" in result


class TestE2AppendTopicClauseToInstruction:
    @pytest.mark.asyncio
    async def test_query_mode_appends_focus_clause(self):
        result = await AppendTopicClauseToInstruction().run(
            base_instruction="Base", topic="ml", mode="query"
        )
        assert "Focus specifically on the topic" in result
        assert "ml" in result

    @pytest.mark.asyncio
    async def test_hint_mode_asks_for_relevance_assessment(self):
        result = await AppendTopicClauseToInstruction().run(
            base_instruction="Base", topic="ml", mode="hint"
        )
        assert "If there is no clear connection" in result

    @pytest.mark.asyncio
    async def test_empty_topic_is_noop(self):
        result = await AppendTopicClauseToInstruction().run(
            base_instruction="Base", topic="   ", mode="query"
        )
        assert result == "Base"

    @pytest.mark.asyncio
    async def test_unknown_mode_raises(self):
        with pytest.raises(ValueError):
            await AppendTopicClauseToInstruction().run(
                base_instruction="Base", topic="ml", mode="other"  # type: ignore[arg-type]
            )


class TestE3AnnotateListPipelineInstructions:
    @pytest.mark.asyncio
    async def test_emits_count_when_documents_present(self):
        result = await AnnotateListPipelineInstructions().run(
            fitted_document_count=4, topic=None, topic_vector_empty=False
        )
        assert any("Publications available in context: 4" in fragment for fragment in result)

    @pytest.mark.asyncio
    async def test_zero_documents_no_count(self):
        result = await AnnotateListPipelineInstructions().run(
            fitted_document_count=0, topic=None, topic_vector_empty=False
        )
        assert result == []

    @pytest.mark.asyncio
    async def test_no_match_instruction_emitted_only_when_topic_present(self):
        # Empty vector + topic ⇒ emit the explicit instruction block.
        with_topic = await AnnotateListPipelineInstructions().run(
            fitted_document_count=2, topic="ml", topic_vector_empty=True
        )
        assert any("INSTRUCTION: No publications matching" in fragment for fragment in with_topic)
        # No topic ⇒ no instruction block, only the count.
        without_topic = await AnnotateListPipelineInstructions().run(
            fitted_document_count=2, topic=None, topic_vector_empty=True
        )
        assert all("INSTRUCTION" not in fragment for fragment in without_topic)
