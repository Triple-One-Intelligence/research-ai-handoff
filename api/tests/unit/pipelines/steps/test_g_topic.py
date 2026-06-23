# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the G-series steps (G1-G6)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.pipelines.models import EvidencePack, PublicationWithAbstract, ThemeDistribution
from app.pipelines.steps.g_topic import (
    AggregatePartnersFromPublications,
    ClassifyPublicationsIntoStrategicThemes,
    FilterPublicationsBySubject,
    FilterToExternalCollaborationScope,
    SelectEvidencePackForSubjectMining,
)
from app.schemas.entities import Publication
from tests.unit.pipelines.conftest import make_entity


class TestG1FilterPublicationsBySubject:
    @pytest.mark.asyncio
    async def test_vector_mode_intersects_with_input(self, mock_ai_service):
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/a", "score": 0.9, "title": "A", "year": 2020,
                 "category": "article", "abstract": ""},
            ]
        )
        step = FilterPublicationsBySubject(ai=mock_ai_service)
        result = await step.run(
            publications=[Publication(doi="10.1/a"), Publication(doi="10.1/b")],
            subject="ml",
            entity=make_entity(),
        )
        assert [pub.doi for pub in result.filtered_publications] == ["10.1/a"]
        assert result.scores == {"10.1/a": 0.9}

    @pytest.mark.asyncio
    async def test_rules_mode_matches_title_substring(self):
        step = FilterPublicationsBySubject(ai=None)
        result = await step.run(
            publications=[
                Publication(doi="10.1/a", title="Machine learning in oncology"),
                Publication(doi="10.1/b", title="Chess theory"),
            ],
            subject="machine learning",
            entity=make_entity(),
            method="rules",
        )
        assert [pub.doi for pub in result.filtered_publications] == ["10.1/a"]

    @pytest.mark.asyncio
    async def test_empty_subject_returns_empty(self):
        step = FilterPublicationsBySubject()
        result = await step.run(
            publications=[Publication(doi="10.1/a")],
            subject="",
            entity=make_entity(),
        )
        assert result.filtered_publications == []

    @pytest.mark.asyncio
    async def test_llm_batch_raises(self):
        step = FilterPublicationsBySubject()
        with pytest.raises(NotImplementedError):
            await step.run(
                publications=[Publication(doi="10.1/a", title="t")],
                subject="topic",
                entity=make_entity(),
                method="llm_batch",
            )


class TestG2FilterToExternalCollaborationScope:
    @pytest.mark.asyncio
    async def test_drops_partners_in_own_org(self):
        items = [
            {"author_id": "x", "organization_id": "own"},
            {"author_id": "y", "organization_id": "external"},
        ]
        result = await FilterToExternalCollaborationScope().run(
            input_kind="edges",
            items=items,
            scope="outside_own_org",
            anchor_entity=make_entity("organization"),
            own_org_id="own",
        )
        assert [item["author_id"] for item in result] == ["y"]

    @pytest.mark.asyncio
    async def test_missing_anchor_returns_items_unchanged(self):
        items = [{"author_id": "x"}]
        result = await FilterToExternalCollaborationScope().run(
            input_kind="edges",
            items=items,
            scope="outside_own_org",
            anchor_entity=make_entity("organization"),
            own_org_id=None,
        )
        assert result == items

    @pytest.mark.asyncio
    async def test_unknown_scope_raises(self):
        with pytest.raises(ValueError):
            await FilterToExternalCollaborationScope().run(
                input_kind="edges",
                items=[],
                scope="other",  # type: ignore[arg-type]
                anchor_entity=make_entity("organization"),
            )


class TestG3AggregatePartnersFromPublications:
    @pytest.mark.asyncio
    async def test_counts_persons_and_returns_sorted_lines(self):
        pubs = [
            {"authors": ["Alice", "Bob"]},
            {"authors": ["Alice", "Carol"]},
            {"authors": ["Alice"]},
        ]
        rows, lines = await AggregatePartnersFromPublications().run(
            publications=pubs, dimension="person"
        )
        # Alice should be first (3 occurrences).
        assert rows[0]["display_name"] == "Alice"
        assert rows[0]["count"] == 3
        assert lines[0].startswith("1. **Alice**")

    @pytest.mark.asyncio
    async def test_counts_organizations(self):
        pubs = [{"organizations": ["X"]}, {"organizations": ["X", "Y"]}]
        rows, _ = await AggregatePartnersFromPublications().run(
            publications=pubs, dimension="organization"
        )
        assert rows[0]["display_name"] == "X"
        assert rows[0]["kind"] == "organization"


class TestG4SelectEvidencePackForSubjectMining:
    @pytest.mark.asyncio
    async def test_above_threshold_uses_titles_only(self):
        items = [
            PublicationWithAbstract(
                publication=Publication(doi=f"10.1/{i}", title=f"T{i}"),
                resolved_abstract=f"A{i}",
            )
            for i in range(150)
        ]
        result = await SelectEvidencePackForSubjectMining().run(
            publication_count=len(items),
            threshold=100,
            publications_with_abstract=items,
        )
        assert isinstance(result, EvidencePack)
        assert result.mode == "titles_only"
        assert all(line.startswith("- T") for line in result.lines)

    @pytest.mark.asyncio
    async def test_below_threshold_includes_abstracts(self):
        items = [
            PublicationWithAbstract(
                publication=Publication(doi="10.1/a", title="T"),
                resolved_abstract="ABS",
            )
        ]
        result = await SelectEvidencePackForSubjectMining().run(
            publication_count=1, threshold=100, publications_with_abstract=items
        )
        assert result.mode == "titles_and_abstracts"
        # Two lines per publication: title bullet + indented abstract.
        assert "ABS" in "\n".join(result.lines)


class TestG6ClassifyPublicationsIntoStrategicThemes:
    @pytest.mark.asyncio
    async def test_stub_reports_everything_as_unclassified(self):
        pubs = [Publication(doi="10.1/a"), Publication(doi="10.1/b")]
        result = await ClassifyPublicationsIntoStrategicThemes().run(publications=pubs)
        assert isinstance(result, ThemeDistribution)
        assert result.entries == {}
        assert result.unclassified_count == 2
