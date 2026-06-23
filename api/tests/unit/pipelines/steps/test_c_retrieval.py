# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the C-series steps (C1-C4)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.pipelines.base import RetrievalStrategy
from app.pipelines.models import PublicationWithAbstract, SimilarPublication
from app.pipelines.steps.c_retrieval import (
    DecideRetrievalStrategy,
    GenerateHydeHypotheticalAbstract,
    PublicationsToEvidenceBlocks,
    VectorRetrievePublications,
    hyde_context_blocks_from_publications,
)
from app.schemas.entities import Publication
from tests.unit.pipelines.conftest import make_entity


class TestC1DecideRetrievalStrategy:
    @pytest.mark.asyncio
    async def test_summary_small_set_picks_graph_first(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="summary",
            publication_count=5,
            graph_first_threshold=10,
            topic=None,
        )
        assert result == RetrievalStrategy.graph_first

    @pytest.mark.asyncio
    async def test_summary_large_set_with_topic_picks_vector_hyde_topic(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="summary",
            publication_count=42,
            graph_first_threshold=10,
            topic="ml",
        )
        assert result == RetrievalStrategy.vector_hyde_topic

    @pytest.mark.asyncio
    async def test_summary_large_set_no_topic_picks_vector_hyde(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="summary",
            publication_count=42,
            graph_first_threshold=10,
            topic=None,
        )
        assert result == RetrievalStrategy.vector_hyde

    @pytest.mark.asyncio
    async def test_recent_no_topic_picks_graph_recent(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="recent",
            publication_count=99,
            graph_first_threshold=10,
            topic=None,
        )
        assert result == RetrievalStrategy.graph_recent

    @pytest.mark.asyncio
    async def test_recent_topic_with_hits_picks_vector_topic(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="recent",
            publication_count=99,
            graph_first_threshold=10,
            topic="ai",
            vector_has_hits=True,
        )
        assert result == RetrievalStrategy.vector_topic

    @pytest.mark.asyncio
    async def test_recent_topic_no_hits_falls_back_to_graph(self):
        result = await DecideRetrievalStrategy().run(
            pipeline_mode="recent",
            publication_count=99,
            graph_first_threshold=10,
            topic="ai",
            vector_has_hits=False,
        )
        assert result == RetrievalStrategy.vector_topic_fallback_graph

    @pytest.mark.asyncio
    async def test_unknown_mode_raises(self):
        with pytest.raises(ValueError):
            await DecideRetrievalStrategy().run(
                pipeline_mode="nope",
                publication_count=1,
                graph_first_threshold=10,
                topic=None,
            )


class TestHydeContextBlocks:
    def test_formats_title_and_abstract_blocks(self):
        items = [
            PublicationWithAbstract(
                publication=Publication(doi="10.1/a", title="Paper A", year=2024, category="article"),
                resolved_abstract="About A.",
            ),
            PublicationWithAbstract(
                publication=Publication(doi="10.1/b", title="Paper B", year=2023, category="article"),
                resolved_abstract="",
            ),
        ]
        blocks = hyde_context_blocks_from_publications(items, max_items=2)
        assert blocks == ["- Paper A\n  Abstract: About A.", "- Paper B"]


class TestC2GenerateHyDE:
    @pytest.mark.asyncio
    async def test_delegates_to_ai_service(self, mock_ai_service):
        mock_ai_service.generate_hypothetical_document = AsyncMock(return_value="hypo")
        step = GenerateHydeHypotheticalAbstract(mock_ai_service)
        result = await step.run(
            prompt="Tell me about X", language="en", entity=make_entity()
        )
        assert result == "hypo"
        mock_ai_service.generate_hypothetical_document.assert_awaited_once()


class TestC3VectorRetrievePublications:
    @pytest.mark.asyncio
    async def test_wraps_rows_as_similar_publication_models(self, mock_ai_service):
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {
                    "doi": "10.1/a",
                    "title": "Paper",
                    "year": 2024,
                    "category": "article",
                    "abstract": "Abstract",
                    "score": 0.91,
                }
            ]
        )
        step = VectorRetrievePublications(mock_ai_service)
        result = await step.run(
            query="topic", entity=make_entity(), language="en", top_k=5
        )
        assert len(result) == 1
        assert isinstance(result[0], SimilarPublication)
        assert result[0].score == 0.91


class TestC4PublicationsToEvidenceBlocks:
    @pytest.mark.asyncio
    async def test_handles_publication_with_abstract(self):
        item = PublicationWithAbstract(
            publication=Publication(
                doi="10.1/a", title="Paper", year=2024, category="article"
            ),
            resolved_abstract="Short abstract.",
        )
        result = await PublicationsToEvidenceBlocks().run([item])
        assert "DOI: 10.1/a" in result[0].core_text
        assert "Title: Paper" in result[0].core_text
        assert result[0].abstract_text == "Abstract: Short abstract."

    @pytest.mark.asyncio
    async def test_includes_authors_on_publication_with_abstract(self):
        item = PublicationWithAbstract(
            publication=Publication(
                doi="10.1/a",
                title="Paper",
                year=2024,
                category="article",
                authors=["Alice A.", "Bob B."],
            ),
            resolved_abstract="Short abstract.",
        )
        result = await PublicationsToEvidenceBlocks().run([item])
        assert result[0].core_text == (
            "DOI: 10.1/a\nTitle: Paper\nYear: 2024\nCategory: article\n"
            "Authors: Alice A.; Bob B."
        )

    @pytest.mark.asyncio
    async def test_handles_similar_publication(self):
        item = SimilarPublication(
            doi="10.1/b", title="Other", year=2020, category="article", abstract="Body", score=0.5
        )
        result = await PublicationsToEvidenceBlocks().run([item])
        assert "DOI: 10.1/b" in result[0].core_text
        assert result[0].abstract_text == "Abstract: Body"

    @pytest.mark.asyncio
    async def test_missing_fields_omitted_from_core_text(self):
        item = SimilarPublication(doi="10.1/x")
        result = await PublicationsToEvidenceBlocks().run([item])
        assert result[0].core_text == "DOI: 10.1/x"

    @pytest.mark.asyncio
    async def test_long_abstract_truncated_with_ellipsis(self):
        long_text = "word " * 300  # ~1500 chars
        item = SimilarPublication(doi="10.1/x", abstract=long_text)
        result = await PublicationsToEvidenceBlocks().run([item])
        # Truncated to ~800 chars with the legacy ellipsis marker.
        assert len(result[0].abstract_text) < 900
        assert result[0].abstract_text.endswith("\u2026")

    @pytest.mark.asyncio
    async def test_empty_abstract_marked_honestly(self):
        # Truthfulness-first: a missing abstract is stated, not silently omitted,
        # so the LLM knows the evidence for this document is title-only.
        item = SimilarPublication(doi="10.1/x", abstract=None)
        result = await PublicationsToEvidenceBlocks().run([item])
        assert result[0].abstract_text == "Abstract: (no abstract available)"

    @pytest.mark.asyncio
    async def test_similar_publication_abstract_equal_to_title_is_dropped(self):
        # Vector retrieval surfaces `pub.abstract` straight from Neo4j; when that
        # value duplicates the title (legacy harvest fallback) the C4 block
        # should omit the abstract line rather than emit "Abstract: <title>".
        item = SimilarPublication(
            doi="10.1/x",
            title="Geophysical characterization",
            abstract="Geophysical characterization",
        )
        result = await PublicationsToEvidenceBlocks().run([item])
        assert result[0].abstract_text == "Abstract: (no abstract available)"
        assert "Title: Geophysical characterization" in result[0].core_text

    @pytest.mark.asyncio
    async def test_similar_publication_real_abstract_preserved(self):
        # A genuinely different abstract must survive the filter so the LLM
        # still receives the topical signal.
        item = SimilarPublication(
            doi="10.1/x",
            title="Geothermal energy",
            abstract="Geothermal energy in the Netherlands has scaled rapidly.",
        )
        result = await PublicationsToEvidenceBlocks().run([item])
        assert (
            result[0].abstract_text
            == "Abstract: Geothermal energy in the Netherlands has scaled rapidly."
        )
