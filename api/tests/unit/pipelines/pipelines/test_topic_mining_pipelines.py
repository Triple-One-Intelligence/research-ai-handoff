# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""End-to-end tests for the topic-mining pipelines."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.output_matching import OutputMatchingOnSubjectPipeline
from app.pipelines.pipelines.top_external_on_subject import (
    TopExternalCollaborationsOnSubjectPipeline,
)
from app.pipelines.pipelines.top_topics import TopResearchTopicsPipeline
from app.schemas.ai import PipelineRequest
from tests.unit.pipelines.conftest import make_entity


class TestOutputMatchingOnSubjectPipeline:
    @pytest.mark.asyncio
    async def test_filters_and_includes_matched_publications(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/match", "title": "ML Paper", "year": 2023, "category": "article", "versions": None},
            {"doi": "10.1/other", "title": "Chess", "year": 2022, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/match", "title": "ML Paper", "year": 2023,
                 "category": "article", "abstract": "About ML.", "score": 0.9},
            ]
        )
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/match": "About ML.",
        }
        pipeline = OutputMatchingOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="ml"),
            state,
        )
        assert "ML Paper" in prompt
        assert "Chess" not in prompt
        # Topic-as-query clause is appended.
        assert "Focus specifically on the topic" in prompt

    @pytest.mark.asyncio
    async def test_empty_topic_short_circuits(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        pipeline = OutputMatchingOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic=None),
            state,
        )
        assert "No publications found." in prompt
        # No vector retrieval when topic is missing.
        mock_ai_service.get_similar_publications.assert_not_called()


class TestTopResearchTopicsPipeline:
    @pytest.mark.asyncio
    async def test_graph_topics_build_ranked_lines_with_citations(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Topics come from canonical HAS_TOPIC aggregation — no LLM mining calls.
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"Paper {i}", "year": 2020, "category": "article", "versions": None}
            for i in range(3)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            f"10.1/{i}": f"Abstract {i}." for i in range(3)
        }
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "biology", "n_outputs": 2, "relevance": 0.9, "dois": ["10.1/0", "10.1/1"]},
            {"topic": "chemistry", "n_outputs": 1, "relevance": 0.8, "dois": ["10.1/2"]},
        ]

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        assert "Research topics (pre-computed" in prompt
        assert "**biology**" in prompt
        assert "2 publications" not in prompt
        assert 'examples: "Paper 0"' in prompt
        # OpenAlex topics are enrichment — the provenance note must ride along.
        assert "OpenAlex topic classification" in prompt
        assert state.debug["evidence_mode"] == "titles_and_abstracts"
        assert state.debug["topic_pool_count"] == 3
        assert state.debug["retrieval_strategy"] == "graph_topic_aggregation"
        assert state.debug["topic_source"] == "graph_has_topic"
        assert len(state.sources) == 3
        assert state.sources[0]["doi"] == "10.1/0"
        # No LLM topic-extraction call should be made anymore.
        mock_ai_service.complete_chat.assert_not_called()

    @pytest.mark.asyncio
    async def test_identical_ranked_lines_on_repeated_runs(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "ML Paper", "year": 2020, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "NLP Paper", "year": 2021, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/a": "About ML.",
            "10.1/b": "About NLP.",
        }
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "machine learning", "n_outputs": 1, "relevance": 0.9, "dois": ["10.1/a"]},
            {"topic": "natural language processing", "n_outputs": 1, "relevance": 0.8, "dois": ["10.1/b"]},
        ]
        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompts = []
        for _ in range(2):
            state = PipelineRunState()
            prompts.append(
                await pipeline.build_user_prompt(
                    PipelineRequest(entity=make_entity("person"), language="en"), state
                )
            )
        assert prompts[0] == prompts[1]
        assert TopResearchTopicsPipeline.kind == "ranked_list"

    @pytest.mark.asyncio
    async def test_organization_uses_org_query_and_graph_topics(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Org topics are a graph aggregation now — no LLM mining, no sampling.
        mock_connections.get_org_publications.return_value = [
            {
                "doi": f"10.1/org-{i}",
                "title": f"Org Paper {i}",
                "year": 2000 + (i % 20),
                "category": "article",
                "versions": None,
            }
            for i in range(150)
        ]
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "biology", "n_outputs": 80, "relevance": 0.7, "dois": ["10.1/org-1"]},
        ]

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"),
            state,
        )

        topics_kwargs = mock_connections.get_entity_top_topics.call_args.kwargs
        assert topics_kwargs["entity_type"] == "organization"
        mock_connections.get_person_publications.assert_not_called()
        mock_ai_service.complete_chat.assert_not_called()

    @pytest.mark.asyncio
    async def test_person_still_uses_full_publication_pool_limit(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        from app.pipelines.constants import PUBLICATION_POOL_LIMIT

        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1/person",
                "title": "Person Paper",
                "year": 2020,
                "category": "article",
                "versions": None,
            }
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/person": "Abstract.",
        }
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "biology", "n_outputs": 1, "relevance": 0.9, "dois": ["10.1/person"]},
        ]

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            state,
        )

        call_kwargs = mock_connections.get_person_publications.call_args.kwargs
        assert call_kwargs["limit"] == PUBLICATION_POOL_LIMIT
        mock_connections.get_org_publications.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_llm_calls_for_topic_ranking(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # The expensive T1/T2 mining (and its result cache) are gone: repeated
        # runs hit only the graph and never the chat or embed models.
        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1/cache",
                "title": "Cached Paper",
                "year": 2020,
                "category": "article",
                "versions": None,
            }
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/cache": "Abstract.",
        }
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "biology", "n_outputs": 1, "relevance": 0.9, "dois": ["10.1/cache"]},
        ]

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        request = PipelineRequest(entity=make_entity("person"), language="en")

        for _ in range(2):
            await pipeline.build_user_prompt(request, PipelineRunState())

        mock_ai_service.complete_chat.assert_not_called()
        assert mock_connections.get_entity_top_topics.call_count == 2


class TestTopExternalCollaborationsOnSubjectPipeline:
    @pytest.mark.asyncio
    async def test_empty_topic_returns_fallback(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        pipeline = TopExternalCollaborationsOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en", topic=None),
            state,
        )
        assert "No external collaborators" in prompt

    @pytest.mark.asyncio
    async def test_with_topic_ranks_real_external_partners(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "ML Paper", "year": 2020, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "Other ML", "year": 2021, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/a", "title": "ML Paper", "year": 2020,
                 "category": "article", "abstract": "", "score": 0.9},
                {"doi": "10.1/b", "title": "Other ML", "year": 2021,
                 "category": "article", "abstract": "", "score": 0.85},
            ]
        )
        mock_connections.get_external_partners_for_outputs.return_value = [
            {"author_id": "oa:A1", "rawName": "Jane Partner", "sharedPubs": 2,
             "external_org": "TU Delft"},
            {"author_id": "oa:A2", "rawName": "John Collab", "sharedPubs": 1,
             "external_org": None},
        ]
        pipeline = TopExternalCollaborationsOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="ml"),
            state,
        )
        # Real co-author partners, ranked by shared on-topic outputs, with the
        # OpenAlex affiliation clearly marked as enrichment.
        assert "**Jane Partner**" in prompt
        assert "current affiliation per OpenAlex: TU Delft" in prompt
        assert "2 shared publications on this subject" in prompt
        # The on-topic DOIs feed the partner lookup.
        kwargs = mock_connections.get_external_partners_for_outputs.call_args.kwargs
        assert set(kwargs["dois"]) == {"10.1/a", "10.1/b"}
