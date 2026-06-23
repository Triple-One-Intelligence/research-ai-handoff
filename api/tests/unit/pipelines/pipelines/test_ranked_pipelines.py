# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""End-to-end tests for the ranked-list pipelines."""

from __future__ import annotations

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.external_partners import (
    ExternalCollaborationPartnersPipeline,
)
from app.pipelines.pipelines.top_collaborators import TopCollaboratorsPipeline
from app.pipelines.pipelines.top_orgs import TopOrganizationsPipeline
from app.schemas.ai import PipelineRequest
from tests.unit.pipelines.conftest import make_entity


class TestTopOrganizationsPipeline:
    @pytest.mark.asyncio
    async def test_person_entity_uses_collab_organizations(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_collab_organizations.return_value = [
            {"name": "MIT", "sharedPubs": 7},
            {"name": "Stanford", "sharedPubs": 4},
        ]
        pipeline = TopOrganizationsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            PipelineRunState(),
        )
        assert "MIT (7 shared publications)" in prompt
        assert "Stanford (4 shared publications)" in prompt
        assert "complete list: 2 entries" in prompt

    @pytest.mark.asyncio
    async def test_org_entity_uses_related_orgs(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_org_related_orgs_ranked.return_value = [
            {"name": "Partner", "sharedMembers": 3}
        ]
        pipeline = TopOrganizationsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"),
            PipelineRunState(),
        )
        assert "Partner (3 shared members)" in prompt

    @pytest.mark.asyncio
    async def test_empty_set_uses_fallback_sentence(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_collab_organizations.return_value = []
        pipeline = TopOrganizationsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            PipelineRunState(),
        )
        assert "No collaborating organizations found." in prompt


class TestTopCollaboratorsPipeline:
    @pytest.mark.asyncio
    async def test_person_entity_uses_ranked_coauthors(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_collaborators_ranked.return_value = [
            {"rawName": "Doe, Jane", "sharedPubs": 5},
            {"rawName": "Roe, R.", "sharedPubs": 4},
        ]
        pipeline = TopCollaboratorsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            PipelineRunState(),
        )
        assert "Doe, Jane (5 shared publications)" in prompt
        assert "Roe, R. (4 shared publications)" in prompt

    @pytest.mark.asyncio
    async def test_org_entity_uses_external_collabs(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_org_external_collaborators_ranked.return_value = [
            {"rawName": "Alice, A.", "sharedPubs": 9}
        ]
        pipeline = TopCollaboratorsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"),
            PipelineRunState(),
        )
        assert "Alice, A. (9 shared publications)" in prompt
        assert "External collaborators" in prompt or "external" in prompt.lower()


class TestExternalCollaborationPartnersPipeline:
    @pytest.mark.asyncio
    async def test_org_uses_external_collaborators_repo_method(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_org_external_collaborators_ranked.return_value = [
            {"author_id": "bob-root", "rawName": "Bob, B.", "sharedPubs": 4}
        ]
        pipeline = ExternalCollaborationPartnersPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"),
            state,
        )
        assert "Bob, B." in prompt
        assert state.entity_mentions == [
            {"id": "bob-root", "type": "person", "label": "Bob, B."},
        ]

    @pytest.mark.asyncio
    async def test_person_uses_global_topic_ranking_in_prompt(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        """Person path embeds publications, queries global vectors, and ranks external authors."""
        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1000/anchor",
                "title": "Anchor work on machine learning",
                "year": 2023,
                "category": None,
                "versions": [],
            }
        ]
        mock_connections.get_person_own_org_values.return_value = ["org-uu"]
        mock_connections.get_person_ids_in_own_orgs.return_value = set()
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1000/anchor": "We study deep models for tabular data.",
        }
        mock_publications_repo.find_similar_by_vector_global.return_value = [
            {
                "doi": "10.1000/other",
                "title": "Related ML paper",
                "year": 2022,
                "category": None,
                "abstract": None,
                "score": 0.91,
            }
        ]
        mock_publications_repo.find_author_roots_for_dois.return_value = [
            {"doi": "10.1000/other", "author_id": "other-person", "rawName": "Zed, Z."},
        ]
        pipeline = ExternalCollaborationPartnersPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            state,
        )
        assert "Zed, Z." in prompt
        assert "topic match score" in prompt.lower()
        assert "topical similarity" in prompt.lower()
        assert state.entity_mentions == [
            {"id": "other-person", "type": "person", "label": "Zed, Z."},
        ]

    @pytest.mark.asyncio
    async def test_person_no_publications_uses_fallback(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = []
        pipeline = ExternalCollaborationPartnersPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            state,
        )
        assert "No external collaborators" in prompt
        assert state.entity_mentions == []

    @pytest.mark.asyncio
    async def test_person_only_internal_candidates_uses_fallback(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1000/anchor",
                "title": "Anchor",
                "year": 2023,
                "category": None,
                "versions": [],
            }
        ]
        mock_connections.get_person_own_org_values.return_value = ["org-uu"]
        mock_publications_repo.find_similar_by_vector_global.return_value = [
            {"doi": "10.1000/other", "score": 0.9, "title": "t", "year": 2020, "category": None, "abstract": None},
        ]
        mock_publications_repo.find_author_roots_for_dois.return_value = [
            {"doi": "10.1000/other", "author_id": "colleague", "rawName": "Col, C."},
        ]
        mock_connections.get_person_ids_in_own_orgs.return_value = {"colleague"}
        pipeline = ExternalCollaborationPartnersPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            state,
        )
        assert "No external collaborators" in prompt
        assert state.entity_mentions == []
