# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""End-to-end tests for the recent-publications pipeline variants."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.recent import (
    RecentPublicationsByTopicPipeline,
    RecentPublicationsPipeline,
)
from app.schemas.ai import PipelineRequest
from tests.unit.pipelines.conftest import make_entity


class TestRecentPublicationsPipeline:
    @pytest.mark.asyncio
    async def test_returns_publications_in_order(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Newest", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "Older", "year": 2020, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/a": "Recent abstract.",
        }
        mock_publications_repo.find_author_roots_for_dois.return_value = [
            {"doi": "10.1/a", "author_id": "p1", "rawName": "Alice Author"},
            {"doi": "10.1/b", "author_id": "p2", "rawName": "Bob Writer"},
        ]
        pipeline = RecentPublicationsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        assert "Newest" in prompt
        assert "Older" in prompt
        assert "Authors: Alice Author" in prompt
        assert "Authors: Bob Writer" in prompt
        assert state.debug["retrieval_strategy"] == "graph_recent"
        # Recent pipeline never calls HyDE.
        mock_ai_service.generate_hypothetical_document.assert_not_called()

    @pytest.mark.asyncio
    async def test_dedupes_near_duplicate_titles(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Paper X", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/a-pre", "title": "paper x", "year": 2023, "category": "article", "versions": None},
        ]
        pipeline = RecentPublicationsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        # Only one numbered evidence block should remain after dedup (ignore
        # "Document [N]" mentions inside the pipeline instruction text).
        assert "Document [1]\n" in prompt
        assert "Document [2]\n" not in prompt


class TestRecentPublicationsByTopicPipeline:
    @pytest.mark.asyncio
    async def test_vector_hit_path_uses_similar_pubs(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/ml", "title": "ML", "year": 2023,
                 "category": "article", "abstract": "About ML.", "score": 0.9},
            ]
        )
        mock_publications_repo.find_author_roots_for_dois.return_value = [
            {"doi": "10.1/ml", "author_id": "p9", "rawName": "ML Author"},
        ]
        pipeline = RecentPublicationsByTopicPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="ml"),
            state,
        )
        assert "ML" in prompt
        assert "Authors: ML Author" in prompt
        # Topic clause must be added.
        assert "Focus specifically on the topic" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic"
        assert "match the requested topic" in prompt

    @pytest.mark.asyncio
    async def test_no_vector_hits_falls_back_to_graph_with_instruction(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_ai_service.get_similar_publications = AsyncMock(return_value=[])
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/x", "title": "Unrelated", "year": 2024, "category": "article", "versions": None}
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/x": "Some abstract.",
        }
        pipeline = RecentPublicationsByTopicPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(
                entity=make_entity("person"), language="en", topic="quantum"
            ),
            state,
        )
        assert "Unrelated" in prompt
        assert "INSTRUCTION: No publications matching the topic 'quantum'" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic_fallback_graph"
