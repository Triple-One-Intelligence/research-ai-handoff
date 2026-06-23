# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the D-series steps (D1-D10)."""

from __future__ import annotations

import pytest

from app.pipelines.models import EvidenceTuple
from app.pipelines.steps.d_budget import (
    BuildNumberedDocumentBlocks,
    ComputeDataBudget,
    FetchRankedCoauthorsForPerson,
    FetchRankedCollaboratingOrganizationsForPerson,
    FetchRankedExternalCollaboratorsForOrganization,
    FetchRankedRelatedOrganizationsForOrganization,
    FitPublicationsToBudget,
    FitRankedLinesToBudget,
    PublicationFitResult,
    ReserveBudgetForGraphSections,
    WrapRankedSectionWithHeader,
    format_ranked_org_lines,
    format_ranked_person_lines,
    trim_ranked_rows_for_llm_context,
)
from app.utils.budget import data_budget, tokens
from tests.unit.pipelines.conftest import make_entity


class TestD1ComputeDataBudget:
    @pytest.mark.asyncio
    async def test_matches_legacy_helper(self):
        entity = make_entity()
        expected = data_budget(entity, "Summarise the research.")
        result = await ComputeDataBudget().run(
            entity=entity, pipeline_instruction="Summarise the research."
        )
        assert result == expected


class TestD2ReserveBudgetForGraphSections:
    @pytest.mark.asyncio
    async def test_subtracts_graph_tokens(self):
        graph = "x" * 400  # 100 tokens
        result = await ReserveBudgetForGraphSections().run(
            total_budget_tokens=200, graph_sections_text=graph
        )
        assert result == 200 - tokens(graph)

    @pytest.mark.asyncio
    async def test_clips_to_zero_when_graph_exceeds_total(self):
        result = await ReserveBudgetForGraphSections().run(
            total_budget_tokens=10, graph_sections_text="x" * 1000
        )
        assert result == 0


class TestD3FitPublicationsToBudget:
    @pytest.mark.asyncio
    async def test_returns_fitted_strings(self):
        ev = [EvidenceTuple(core_text="DOI: 10.1/a", abstract_text="Abstract: A")]
        result = await FitPublicationsToBudget().run(evidence=ev, budget_tokens=10000)
        assert isinstance(result, PublicationFitResult)
        assert result.blocks == ["DOI: 10.1/a\nAbstract: A"]
        assert result.pubs_stripped_from_budget == 0

    @pytest.mark.asyncio
    async def test_zero_budget_returns_empty(self):
        ev = [EvidenceTuple(core_text="DOI: 10.1/a", abstract_text="Abstract: A")]
        result = await FitPublicationsToBudget().run(evidence=ev, budget_tokens=0)
        assert result.blocks == []
        assert result.pubs_stripped_from_budget == 1

    @pytest.mark.asyncio
    async def test_reports_stripped_publications(self):
        long_core = "x" * 400
        ev = [
            EvidenceTuple(core_text=long_core, abstract_text=""),
            EvidenceTuple(core_text=long_core, abstract_text=""),
        ]
        result = await FitPublicationsToBudget().run(evidence=ev, budget_tokens=tokens(long_core) + 5)
        assert len(result.blocks) == 1
        assert result.pubs_stripped_from_budget == 1


class TestD4BuildNumberedDocumentBlocks:
    @pytest.mark.asyncio
    async def test_numbers_blocks_starting_at_one(self):
        result = await BuildNumberedDocumentBlocks().run(["BlockA", "BlockB"])
        assert result == "Document [1]\nBlockA\n\nDocument [2]\nBlockB"

    @pytest.mark.asyncio
    async def test_empty_input_returns_empty_string(self):
        assert await BuildNumberedDocumentBlocks().run([]) == ""


class TestD5D6D7D8FetchRanked:
    @pytest.mark.asyncio
    async def test_d5_person_collab_organizations(self, mock_connections):
        mock_connections.get_person_collab_organizations.return_value = [
            {"name": "MIT", "sharedPubs": 7}
        ]
        result = await FetchRankedCollaboratingOrganizationsForPerson(mock_connections).run(
            person_id="p1", limit=10
        )
        assert result[0]["sharedPubs"] == 7

    @pytest.mark.asyncio
    async def test_d6_org_related(self, mock_connections):
        mock_connections.get_org_related_orgs_ranked.return_value = [
            {"name": "X", "sharedMembers": 3}
        ]
        result = await FetchRankedRelatedOrganizationsForOrganization(mock_connections).run(
            organization_id="o1", limit=5
        )
        assert result[0]["sharedMembers"] == 3

    @pytest.mark.asyncio
    async def test_d7_person_coauthors(self, mock_connections):
        mock_connections.get_person_collaborators_ranked.return_value = [
            {"rawName": "Doe, J.", "sharedPubs": 5}
        ]
        result = await FetchRankedCoauthorsForPerson(mock_connections).run(person_id="p1", limit=5)
        assert result[0]["sharedPubs"] == 5

    @pytest.mark.asyncio
    async def test_d8_org_external(self, mock_connections):
        mock_connections.get_org_external_collaborators_ranked.return_value = [
            {"rawName": "Bob, B.", "sharedPubs": 2}
        ]
        result = await FetchRankedExternalCollaboratorsForOrganization(mock_connections).run(
            organization_id="o1", limit=5
        )
        assert result[0]["sharedPubs"] == 2


class TestD9FitRankedLinesToBudget:
    @pytest.mark.asyncio
    async def test_keeps_only_lines_that_fit(self):
        lines = ["a" * 4, "b" * 4]  # 1 token each
        result = await FitRankedLinesToBudget().run(lines=lines, budget_tokens=1)
        assert result == [lines[0]]


class TestD10WrapRankedSectionWithHeader:
    @pytest.mark.asyncio
    async def test_singular(self):
        result = await WrapRankedSectionWithHeader().run(
            section_label="Orgs", fitted_lines=["1. A"]
        )
        assert result.startswith("Orgs (complete list: 1 entry)")

    @pytest.mark.asyncio
    async def test_plural(self):
        result = await WrapRankedSectionWithHeader().run(
            section_label="Orgs", fitted_lines=["1. A", "2. B"]
        )
        assert result.startswith("Orgs (complete list: 2 entries)")

    @pytest.mark.asyncio
    async def test_empty_returns_header_only(self):
        result = await WrapRankedSectionWithHeader().run(
            section_label="Orgs", fitted_lines=[]
        )
        assert result == "Orgs (complete list: 0 entries)"


class TestRankedLineFormatters:
    def test_org_lines(self):
        result = format_ranked_org_lines(
            [{"name": "MIT", "sharedPubs": 7}], "sharedPubs", "shared publications"
        )
        assert result == ["1. MIT (7 shared publications)"]

    def test_person_lines_clean_name(self):
        # "Smith, J.#uuid" should clean the trailing UUID suffix.
        result = format_ranked_person_lines(
            [{"rawName": "Smith, J.#x", "sharedPubs": 3}],
            "sharedPubs",
            "shared publications",
        )
        assert result == ["1. Smith, J. (3 shared publications)"]


class TestTrimRankedRowsForLlmContext:
    """Semantic prefix trimming for ranked org/person rows before LLM context."""

    def test_seven_way_tie_then_tail_drops_to_one(self):
        # Mirrors the user scenario: a plateau of 7 shared publications then a long tail at 1.
        rows = [{"name": f"Org{i}", "sharedPubs": 7} for i in range(7)]
        rows += [{"name": f"Tail{i}", "sharedPubs": 1} for i in range(8)]
        trimmed = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=50)
        assert len(trimmed) == 7
        assert trimmed[-1]["sharedPubs"] == 7

    def test_top_five_includes_all_ties_at_fifth_place(self):
        rows = [{"name": f"A{i}", "sharedPubs": 10} for i in range(4)]
        rows += [{"name": f"B{i}", "sharedPubs": 9} for i in range(3)]
        trimmed = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=50)
        assert len(trimmed) == 7

    def test_max_rows_caps_a_flat_list(self):
        rows = [{"name": f"X{i}", "sharedPubs": 1} for i in range(30)]
        trimmed = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=20)
        assert len(trimmed) == 20

    def test_fewer_than_five_rows_uses_elbow_only(self):
        rows = [
            {"name": "High", "sharedPubs": 10},
            {"name": "Low", "sharedPubs": 1},
        ]
        trimmed = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=15)
        assert len(trimmed) == 1
