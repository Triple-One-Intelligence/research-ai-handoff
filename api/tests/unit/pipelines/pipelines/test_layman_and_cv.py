# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""End-to-end build_user_prompt tests for the layman and CV pipelines."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.cv import NwoCvPipeline
from app.pipelines.pipelines.layman import LaymanSummaryPipeline
from app.schemas.ai import PipelineRequest
from tests.unit.pipelines.conftest import make_entity


class TestLaymanSummaryPipeline:
    @pytest.mark.asyncio
    async def test_graph_first_path_includes_documents_and_graph(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Three pubs (below graph-first threshold) and no topic → graph_first.
        # Locks in the unchanged default behaviour for small careers.
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"Paper {i}", "year": 2020 + i, "category": "article", "versions": None}
            for i in range(3)
        ]
        mock_connections.get_person_organizations.return_value = [
            {"organization_id": "o1", "name": "MIT"}
        ]
        mock_connections.get_person_collaborators_ranked.return_value = [
            {"rawName": "Smith, J.", "sharedPubs": 3}
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/0": "Abstract for paper 0.",
        }
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )

        # All three pubs reach the prompt and graph context is rendered.
        assert "Paper 0" in prompt
        assert "MIT" in prompt
        assert "Smith, J." in prompt
        assert "Document [1]" in prompt
        # HyDE / vector retrieval / G1 must NOT run on the no-topic small-set path.
        mock_ai_service.generate_hypothetical_document.assert_not_called()
        mock_ai_service.get_similar_publications.assert_not_called()
        assert state.debug["retrieval_strategy"] == "graph_first"
        assert len(state.sources) == 3

    @pytest.mark.asyncio
    async def test_includes_precomputed_research_areas_when_mining_succeeds(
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
        # Topic mining sources canonical HAS_TOPIC themes from the graph.
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "machine learning", "n_outputs": 2, "relevance": 1.0,
             "dois": ["10.1/a", "10.1/b"]},
        ]
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])

        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )

        assert "Pre-computed research areas" in prompt
        assert "PRE-COMPUTED RESEARCH AREAS" not in prompt
        assert "THEME LAYOUT" in prompt
        assert "**machine learning**" in prompt
        assert "2 publications" not in prompt
        assert state.debug["topic_mining_topic_canonical_count"] == 1
        assert len(state.sources) == 2

    @pytest.mark.asyncio
    async def test_no_publications_emits_honesty_instruction(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = []
        mock_connections.get_person_organizations.return_value = [
            {"organization_id": "o1", "name": "MIT"}
        ]
        mock_connections.get_person_collaborators_ranked.return_value = []
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        assert "No publication documents are in context" in prompt
        assert "Do not describe research themes" in prompt
        assert "Document [" not in prompt
        assert state.sources == []

    @pytest.mark.asyncio
    async def test_organisation_layman_appends_portfolio_narrative_rules(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Organisation narrative profiles get scope/voice rules and T1/T2 theme hints.
        mock_connections.get_org_publications.return_value = [
            {"doi": f"10.1/org{i}", "title": f"Org Paper {i}", "year": 2020 + i, "category": "article", "versions": None}
            for i in range(3)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/org0": "Abstract about organisational research themes.",
            "10.1/org1": "More poultry health research.",
            "10.1/org2": "Veterinary diagnostics overview.",
        }
        mock_ai_service.complete_chat = AsyncMock(
            return_value=(
                '[{"doc": 1, "topics": ["poultry health"]}, '
                '{"doc": 2, "topics": ["poultry health"]}, '
                '{"doc": 3, "topics": ["veterinary diagnostics"]}]'
            )
        )
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization", label="Test Institute"), language="en"),
            state,
        )

        assert "ORGANISATION SCOPE" in prompt
        assert "Pre-computed research areas" in prompt
        assert "THEME LAYOUT" in prompt
        assert "Org Paper 0" in prompt
        mock_connections.get_org_publications.assert_called()
        mock_connections.get_person_publications.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_topic_large_set_uses_topic_mined_path(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Above GRAPH_FIRST_THRESHOLD and NO topic → T1/T2 topic_mined evidence path.
        from app.pipelines.constants import GRAPH_FIRST_THRESHOLD

        pub_count = GRAPH_FIRST_THRESHOLD + 1
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"Paper {i}", "year": 2020 + i, "category": "article", "versions": None}
            for i in range(pub_count)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            f"10.1/{i}": f"Abstract for paper {i}." for i in range(pub_count)
        }
        # Topic mining sources canonical HAS_TOPIC themes from the graph;
        # the cited DOIs map to documents 1, 2 and 61 of the pool.
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "machine learning", "n_outputs": 3, "relevance": 1.0,
             "dois": ["10.1/0", "10.1/1", "10.1/60"]},
        ]
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )

        mock_ai_service.generate_hypothetical_document.assert_not_called()
        mock_ai_service.get_similar_publications.assert_not_called()
        assert "Paper 0" in prompt
        assert "Paper 1" in prompt
        assert "Paper 60" in prompt
        assert "Paper 2" not in prompt
        assert "Pre-computed research areas" in prompt
        assert "supporting documents: [1][2][3]" in prompt
        assert "If there is no clear connection" not in prompt
        assert state.debug["retrieval_strategy"] == "topic_mined"
        assert state.debug["hyde_used"] is False
        assert state.debug["topic_mined_selected_count"] == 3
        assert len(state.sources) == 3

    @pytest.mark.asyncio
    async def test_small_set_with_topic_runs_g1_filter(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # Three pubs + topic: even a tiny pool is now run through G1 so only
        # publications semantically close to the topic reach the LLM.
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/bh", "title": "Black hole firewalls", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/osc", "title": "Quantum harmonic oscillators", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/gauge", "title": "Past and future of gauge theory", "year": 2020, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/bh": "All about black holes and firewalls.",
        }
        # G1 keeps only the black-hole paper: simulates the vector index
        # picking out the on-topic DOI from the entity's pub set.
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/bh", "title": "Black hole firewalls", "year": 2024,
                 "category": "article", "abstract": "About black holes.", "score": 0.95},
            ]
        )
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="black holes"),
            state,
        )

        # G1 is invoked and HyDE is NOT (G1 embeds the topic directly).
        mock_ai_service.get_similar_publications.assert_awaited_once()
        mock_ai_service.generate_hypothetical_document.assert_not_called()
        # On-topic title is in the prompt; off-topic titles must not appear.
        assert "Black hole firewalls" in prompt
        assert "Quantum harmonic oscillators" not in prompt
        assert "gauge theory" not in prompt.lower()
        # Hint clause is appended when a topic is supplied (even on hits) so the
        # LLM is reminded to be honest if a section lacks supporting content.
        assert "If there is no clear connection" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic"
        assert state.debug["filtered_count"] == 1
        assert state.debug["topic"] == "black holes"

    @pytest.mark.asyncio
    async def test_topic_with_no_hits_falls_back_with_notice(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # G1 returns nothing → fall back to head of the wide pool with an
        # explicit "no publications matching" notice so the LLM is honest.
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Title A", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "Title B", "year": 2023, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(return_value=[])
        pipeline = LaymanSummaryPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="black holes"),
            state,
        )

        # G1 was attempted; HyDE never runs on the topic path.
        mock_ai_service.get_similar_publications.assert_awaited_once()
        mock_ai_service.generate_hypothetical_document.assert_not_called()
        # The fallback notice is in the prompt and references the topic.
        assert "No publications matching the topic 'black holes'" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic_fallback_graph"
        assert state.debug["filtered_count"] == 0


class TestNwoCvPipeline:
    @pytest.mark.asyncio
    async def test_includes_precomputed_research_areas_suffix_for_cv(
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
        # Topic mining sources canonical HAS_TOPIC themes from the graph.
        mock_connections.get_entity_top_topics.return_value = [
            {"topic": "machine learning", "n_outputs": 2, "relevance": 1.0,
             "dois": ["10.1/a", "10.1/b"]},
        ]
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])
        pipeline = NwoCvPipeline(mock_connections, mock_publications_repo, mock_ai_service)
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )

        assert "Pre-computed research areas" in prompt
        assert "PRE-COMPUTED RESEARCH AREAS" in prompt

    @pytest.mark.asyncio
    async def test_no_topic_keeps_graph_first_default(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # CV with no topic behaves exactly like layman: graph_first on small
        # sets, no vector calls, no topic clause. Locks in the default path.
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"T{i}", "year": 2020 + i, "category": "article", "versions": None}
            for i in range(12)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            f"10.1/{i}": f"Abstract {i}." for i in range(12)
        }
        pipeline = NwoCvPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )

        # Default path: every fetched pub reaches the LLM, no topic clause.
        assert "Document [1]" in prompt
        assert "If there is no clear connection" not in prompt
        mock_ai_service.get_similar_publications.assert_not_called()
        mock_ai_service.generate_hypothetical_document.assert_not_called()
        assert state.debug["retrieval_strategy"] == "graph_first"

    @pytest.mark.asyncio
    async def test_organisation_cv_has_no_layman_org_suffix(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # The layman-only organisation suffix must not alter the CV instruction text.
        mock_connections.get_org_publications.return_value = [
            {"doi": "10.1/x", "title": "Solo", "year": 2024, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {"10.1/x": "Abstract."}
        pipeline = NwoCvPipeline(mock_connections, mock_publications_repo, mock_ai_service)
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"), state
        )

        assert "ORGANISATION SCOPE" not in prompt
        assert "Research areas" in prompt

    @pytest.mark.asyncio
    async def test_topic_drives_vector_filter_and_clause(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # CV with topic must run G1 just like the layman pipeline so the CV
        # contains only publications semantically close to the topic.
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/bh", "title": "Black hole firewalls", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/osc", "title": "Quantum harmonic oscillators", "year": 2024, "category": "article", "versions": None},
            {"doi": "10.1/gauge", "title": "Past and future of gauge theory", "year": 2020, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/bh": "All about black holes and firewalls.",
        }
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/bh", "title": "Black hole firewalls", "year": 2024,
                 "category": "article", "abstract": "About black holes.", "score": 0.95},
            ]
        )
        pipeline = NwoCvPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="black holes"),
            state,
        )

        mock_ai_service.get_similar_publications.assert_awaited_once()
        mock_ai_service.generate_hypothetical_document.assert_not_called()
        assert "Black hole firewalls" in prompt
        assert "Quantum harmonic oscillators" not in prompt
        assert "gauge theory" not in prompt.lower()
        assert "If there is no clear connection" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic"
        assert state.debug["filtered_count"] == 1
        assert state.debug["topic"] == "black holes"

    @pytest.mark.asyncio
    async def test_topic_with_no_hits_falls_back_with_notice(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # CV mirrors layman's zero-hits fallback: emit a notice that the topic
        # could not be matched against this researcher's publications.
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Title A", "year": 2024, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(return_value=[])
        pipeline = NwoCvPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="black holes"),
            state,
        )

        assert "No publications matching the topic 'black holes'" in prompt
        assert state.debug["retrieval_strategy"] == "vector_topic_fallback_graph"
