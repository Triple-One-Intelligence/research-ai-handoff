# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the B-series steps (B1a-B3)."""

from __future__ import annotations

import pytest

from app.pipelines.models import OrganizationGraphContext, PersonGraphContext
from app.pipelines.steps.b_graph import (
    FetchOrganizationGraphContext,
    FetchOrganizationMembers,
    FetchOrganizationRelatedOrganizations,
    FetchPersonAffiliations,
    FetchPersonGraphContext,
    FetchPersonTopCollaborators,
    RenderGraphContextSections,
)


class TestB1aPersonAffiliations:
    @pytest.mark.asyncio
    async def test_returns_repo_rows(self, mock_connections):
        mock_connections.get_person_organizations.return_value = [
            {"organization_id": "o1", "name": "MIT"}
        ]
        step = FetchPersonAffiliations(mock_connections)
        result = await step.run(person_id="p1", limit=10)
        assert result == [{"organization_id": "o1", "name": "MIT"}]


class TestB1bPersonTopCollaborators:
    @pytest.mark.asyncio
    async def test_uses_ranked_query(self, mock_connections):
        mock_connections.get_person_collaborators_ranked.return_value = [
            {"rawName": "Smith, J.", "sharedPubs": 3}
        ]
        step = FetchPersonTopCollaborators(mock_connections)
        result = await step.run(person_id="p1", limit=5)
        assert result[0]["sharedPubs"] == 3


class TestB1PersonGraphContext:
    @pytest.mark.asyncio
    async def test_merges_substeps_into_context(self, mock_connections):
        mock_connections.get_person_organizations.return_value = [
            {"organization_id": "o1", "name": "MIT"}
        ]
        mock_connections.get_person_collaborators_ranked.return_value = [
            {"rawName": "Smith, J.", "sharedPubs": 3}
        ]
        facade = FetchPersonGraphContext(
            affiliations=FetchPersonAffiliations(mock_connections),
            collaborators=FetchPersonTopCollaborators(mock_connections),
        )
        result = await facade.run(
            person_id="p1", affiliations_limit=5, collaborators_limit=5
        )
        assert isinstance(result, PersonGraphContext)
        assert result.affiliations_rows[0]["name"] == "MIT"
        assert result.collaborators_rows[0]["rawName"] == "Smith, J."


class TestB2OrganizationGraphContext:
    @pytest.mark.asyncio
    async def test_merges_members_and_related(self, mock_connections):
        mock_connections.get_org_members.return_value = [
            {"author_id": "a1", "rawName": "Doe, J."}
        ]
        mock_connections.get_org_related_orgs_ranked.return_value = [
            {"name": "Partner", "sharedMembers": 4}
        ]
        facade = FetchOrganizationGraphContext(
            members=FetchOrganizationMembers(mock_connections),
            related=FetchOrganizationRelatedOrganizations(mock_connections),
        )
        result = await facade.run(
            organization_id="o1", members_limit=5, related_orgs_limit=5
        )
        assert isinstance(result, OrganizationGraphContext)
        assert result.members_rows[0]["author_id"] == "a1"
        assert result.related_orgs_rows[0]["sharedMembers"] == 4


class TestB3RenderGraphContextSections:
    @pytest.mark.asyncio
    async def test_renders_person_sections(self):
        ctx = PersonGraphContext(
            affiliations_rows=[{"organization_id": "o1", "name": "MIT"}],
            collaborators_rows=[{"rawName": "Smith, J.", "sharedPubs": 3}],
        )
        sections = await RenderGraphContextSections().run(ctx)
        joined = "\n\n".join(sections)
        assert "Known affiliations:" in joined
        assert "  - MIT" in joined
        assert "Known top collaborators:" in joined
        assert "Smith, J. (3 shared publications)" in joined

    @pytest.mark.asyncio
    async def test_renders_organization_sections(self):
        ctx = OrganizationGraphContext(
            members_rows=[{"rawName": "Doe, J."}],
            related_orgs_rows=[{"name": "Partner Inc.", "sharedMembers": 4}],
        )
        sections = await RenderGraphContextSections().run(ctx)
        joined = "\n\n".join(sections)
        assert "Known members:" in joined
        assert "Doe, J." in joined
        assert "Partner Inc. (4 shared members)" in joined

    @pytest.mark.asyncio
    async def test_empty_context_returns_empty(self):
        sections = await RenderGraphContextSections().run(PersonGraphContext())
        assert sections == []
