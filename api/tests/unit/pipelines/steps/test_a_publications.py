# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the A-series steps (A1-A6)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.pipelines.models import PublicationWithAbstract
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    DeduplicatePublicationsByNormalizedTitle,
    FetchAbstractsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
    strip_title_as_abstract,
)
from app.schemas.entities import Publication
from tests.unit.pipelines.conftest import make_entity


class TestA1FetchPublicationsForEntity:
    @pytest.mark.asyncio
    async def test_routes_person_entity_to_person_query(self, mock_connections):
        mock_connections.get_person_publications.return_value = [{"doi": "10.1/a"}]
        step = FetchPublicationsForEntity(mock_connections)
        rows = await step.run(entity=make_entity("person"), limit=10)
        assert rows == [{"doi": "10.1/a"}]
        mock_connections.get_person_publications.assert_called_once()
        mock_connections.get_org_publications.assert_not_called()

    @pytest.mark.asyncio
    async def test_routes_org_entity_to_org_query(self, mock_connections):
        mock_connections.get_org_publications.return_value = [{"doi": "10.1/o"}]
        step = FetchPublicationsForEntity(mock_connections)
        rows = await step.run(entity=make_entity("organization"), limit=10)
        assert rows == [{"doi": "10.1/o"}]
        mock_connections.get_org_publications.assert_called_once()
        mock_connections.get_person_publications.assert_not_called()


class TestA2FormatPublicationRows:
    @pytest.mark.asyncio
    async def test_converts_to_publication_models(self):
        rows = [{"doi": "10.1/a", "title": "Paper", "year": 2020, "category": "article"}]
        result = await FormatPublicationRows().run(rows)
        assert len(result) == 1
        assert result[0].doi == "10.1/a"
        assert result[0].title == "Paper"

    @pytest.mark.asyncio
    async def test_empty_rows_return_empty_list(self):
        assert await FormatPublicationRows().run([]) == []


class TestA3CollectDoiUniverse:
    @pytest.mark.asyncio
    async def test_collects_unique_dois_including_versions(self):
        pubs = [
            Publication(doi="10.1/a", versions=[{"doi": "10.1/a-pre"}]),
            Publication(doi="10.1/b"),
            # Duplicate of a: should appear once.
            Publication(doi="10.1/a"),
        ]
        result = await CollectDoiUniverse().run(pubs)
        # Order: representative DOIs in input order, version DOIs interleaved.
        assert result == ["10.1/a", "10.1/a-pre", "10.1/b"]

    @pytest.mark.asyncio
    async def test_no_versions(self):
        result = await CollectDoiUniverse().run([Publication(doi="10.1/a")])
        assert result == ["10.1/a"]


class TestA4FetchAbstractsByDoi:
    @pytest.mark.asyncio
    async def test_empty_input_short_circuits(self, mock_publications_repo):
        step = FetchAbstractsByDoi(mock_publications_repo)
        result = await step.run([])
        assert result == {}
        mock_publications_repo.find_abstracts_by_doi.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_repo_lookup(self, mock_publications_repo):
        mock_publications_repo.find_abstracts_by_doi.return_value = {"10.1/a": "abs"}
        step = FetchAbstractsByDoi(mock_publications_repo)
        result = await step.run(["10.1/a"])
        assert result == {"10.1/a": "abs"}


class TestA5AttachAbstractsToPublications:
    @pytest.mark.asyncio
    async def test_resolves_representative_doi(self):
        result = await AttachAbstractsToPublications().run(
            [Publication(doi="10.1/a")], {"10.1/a": "Direct abstract"}
        )
        assert isinstance(result[0], PublicationWithAbstract)
        assert result[0].resolved_abstract == "Direct abstract"

    @pytest.mark.asyncio
    async def test_falls_back_to_version_doi(self):
        pub = Publication(doi="10.1/a", versions=[{"doi": "10.1/a-pre"}])
        result = await AttachAbstractsToPublications().run([pub], {"10.1/a-pre": "Version abs"})
        assert result[0].resolved_abstract == "Version abs"

    @pytest.mark.asyncio
    async def test_no_abstract_returns_empty_string(self):
        result = await AttachAbstractsToPublications().run([Publication(doi="10.1/a")], {})
        assert result[0].resolved_abstract == ""

    @pytest.mark.asyncio
    async def test_primary_doi_wins_over_version(self):
        pub = Publication(doi="10.1/a", versions=[{"doi": "10.1/v"}])
        result = await AttachAbstractsToPublications().run(
            [pub], {"10.1/a": "primary", "10.1/v": "version"}
        )
        assert result[0].resolved_abstract == "primary"

    @pytest.mark.asyncio
    async def test_abstract_equal_to_title_is_treated_as_missing(self):
        # Legacy title-as-abstract: A5 should drop it so the prompt does
        # not duplicate the title in an "Abstract: …" line.
        pub = Publication(doi="10.1/a", title="Geophysical characterization")
        result = await AttachAbstractsToPublications().run(
            [pub], {"10.1/a": "Geophysical characterization"}
        )
        assert result[0].resolved_abstract == ""

    @pytest.mark.asyncio
    async def test_abstract_equal_to_title_case_and_whitespace_insensitive(self):
        # Cosmetic differences (leading newline, mixed case) must not bypass the
        # filter — the underlying text is still identical.
        pub = Publication(doi="10.1/a", title="Paper About Things")
        result = await AttachAbstractsToPublications().run(
            [pub], {"10.1/a": "  paper about things\n"}
        )
        assert result[0].resolved_abstract == ""

    @pytest.mark.asyncio
    async def test_genuine_abstract_is_preserved(self):
        # The filter must not strip legitimately different abstract text, even
        # when it happens to start with the title's first word.
        pub = Publication(doi="10.1/a", title="Geothermal energy")
        result = await AttachAbstractsToPublications().run(
            [pub], {"10.1/a": "Geothermal energy in the Netherlands shows promise…"}
        )
        assert result[0].resolved_abstract == "Geothermal energy in the Netherlands shows promise…"

    @pytest.mark.asyncio
    async def test_version_doi_abstract_equal_to_title_is_dropped(self):
        # Title comparison uses the representative publication's title because
        # version DOIs share that title in the merged Publication model.
        pub = Publication(
            doi="10.1/a",
            title="Induced seismicity",
            versions=[{"doi": "10.1/v"}],
        )
        result = await AttachAbstractsToPublications().run(
            [pub], {"10.1/v": "Induced seismicity"}
        )
        assert result[0].resolved_abstract == ""


class TestStripTitleAsAbstract:
    def test_empty_abstract_yields_empty(self):
        # The helper is the canonical "no abstract" sentinel producer.
        assert strip_title_as_abstract("", "Title") == ""
        assert strip_title_as_abstract(None, "Title") == ""

    def test_missing_title_keeps_abstract(self):
        # Without a title there is nothing to compare against, so the abstract
        # is trusted verbatim.
        assert strip_title_as_abstract("Real abstract", None) == "Real abstract"
        assert strip_title_as_abstract("Real abstract", "") == "Real abstract"

    def test_exact_match_is_dropped(self):
        assert strip_title_as_abstract("Same text", "Same text") == ""

    def test_case_insensitive_match_is_dropped(self):
        assert strip_title_as_abstract("same text", "SAME TEXT") == ""

    def test_whitespace_trim_match_is_dropped(self):
        assert strip_title_as_abstract("  Same text  \n", "Same text") == ""

    def test_different_text_is_preserved(self):
        assert (
            strip_title_as_abstract("Long real abstract describing methods…", "Short title")
            == "Long real abstract describing methods…"
        )


class TestA6DeduplicatePublicationsByNormalizedTitle:
    @pytest.mark.asyncio
    async def test_drops_duplicate_title_keeps_first(self):
        pubs = [
            Publication(doi="10.1/a", title="Paper", year=2024),
            Publication(doi="10.1/a-pre", title="paper", year=2023),
            Publication(doi="10.1/b", title="Other Paper", year=2024),
        ]
        result = await DeduplicatePublicationsByNormalizedTitle().run(pubs)
        assert [pub.doi for pub in result] == ["10.1/a", "10.1/b"]

    @pytest.mark.asyncio
    async def test_keeps_entries_with_blank_titles(self):
        pubs = [
            Publication(doi="10.1/a", title=None),
            Publication(doi="10.1/b", title=""),
        ]
        result = await DeduplicatePublicationsByNormalizedTitle().run(pubs)
        # Both untitled entries pass through — A6 can't safely dedupe them.
        assert len(result) == 2


class TestAttachAbstractsForEvidenceBundle:
    """Composite A6 + A3–A5 path shared by multiple synthesis pipelines."""

    @pytest.mark.asyncio
    async def test_always_fetches_when_no_threshold(self):
        pubs = [Publication(doi="10.1/a", title="T")]
        abstracts_step = MagicMock()
        abstracts_step.run = AsyncMock(return_value={"10.1/a": "abstract"})
        items = await attach_abstracts_for_evidence_bundle(
            publications=pubs,
            collect_dois=CollectDoiUniverse(),
            fetch_abstracts=abstracts_step,
            attach_abstracts=AttachAbstractsToPublications(),
            titles_only_when_over=None,
        )
        assert len(items) == 1
        assert items[0].resolved_abstract == "abstract"
        abstracts_step.run.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_skips_fetch_when_over_threshold(self):
        pubs = [Publication(doi=f"10.1/a{i}", title="T") for i in range(3)]
        abstracts_step = MagicMock()
        abstracts_step.run = AsyncMock()
        items = await attach_abstracts_for_evidence_bundle(
            publications=pubs,
            collect_dois=CollectDoiUniverse(),
            fetch_abstracts=abstracts_step,
            attach_abstracts=AttachAbstractsToPublications(),
            titles_only_when_over=2,
        )
        assert len(items) == 3
        assert all(item.resolved_abstract == "" for item in items)
        abstracts_step.run.assert_not_called()

    @pytest.mark.asyncio
    async def test_runs_dedupe_before_fetch(self):
        pubs = [
            Publication(doi="10.1/a", title="Same"),
            Publication(doi="10.1/b", title="same"),
        ]
        abstracts_step = MagicMock()
        abstracts_step.run = AsyncMock(return_value={})
        items = await attach_abstracts_for_evidence_bundle(
            publications=pubs,
            collect_dois=CollectDoiUniverse(),
            fetch_abstracts=abstracts_step,
            attach_abstracts=AttachAbstractsToPublications(),
            dedupe_step=DeduplicatePublicationsByNormalizedTitle(),
        )
        assert len(items) == 1
        dois_passed = abstracts_step.run.await_args[0][0]
        assert dois_passed == ["10.1/a"]

    @pytest.mark.asyncio
    async def test_fetches_authors_when_requested(self):
        pubs = [Publication(doi="10.1/a", title="T")]
        abstracts_step = MagicMock()
        abstracts_step.run = AsyncMock(return_value={})
        authors_step = MagicMock()
        authors_step.run = AsyncMock(
            return_value={"10.1/a": ["Jane Doe", "John Smith"]}
        )
        items = await attach_abstracts_for_evidence_bundle(
            publications=pubs,
            collect_dois=CollectDoiUniverse(),
            fetch_abstracts=abstracts_step,
            attach_abstracts=AttachAbstractsToPublications(),
            fetch_authors=authors_step,
        )
        assert items[0].publication.authors == ["Jane Doe", "John Smith"]
        authors_step.run.assert_awaited_once_with(["10.1/a"])
