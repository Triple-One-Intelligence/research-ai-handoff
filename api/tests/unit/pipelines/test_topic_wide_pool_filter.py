# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``topic_wide_pool_filter``."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.pipelines.steps.g_topic import G1Result
from app.pipelines.topic_wide_pool_filter import load_wide_pool_and_filter_by_subject
from app.schemas.entities import Publication
from tests.unit.pipelines.conftest import make_entity


@pytest.fixture
def pipeline_request():
    req = MagicMock()
    req.entity = make_entity("person")
    req.publication_year_from = None
    req.publication_year_to = None
    req.language = "en"
    return req


@pytest.mark.asyncio
async def test_forwards_g1_top_k(monkeypatch, pipeline_request):
    pubs = [Publication(doi="10.1/a", title="A")]

    async def mock_fetch(**kwargs):
        return pubs

    monkeypatch.setattr(
        "app.pipelines.topic_wide_pool_filter.fetch_publications_year_desc_for_request",
        mock_fetch,
    )
    filter_step = MagicMock()
    filter_step.run = AsyncMock(return_value=G1Result(filtered_publications=pubs, scores={}))
    outcome = await load_wide_pool_and_filter_by_subject(
        fetch_step=MagicMock(),
        format_step=MagicMock(),
        filter_step=filter_step,
        req=pipeline_request,
        topic="climate",
        pool_limit=100,
        g1_top_k=33,
        empty_evidence_fallback_head=None,
    )
    assert outcome.evidence_publications == pubs
    assert filter_step.run.await_args.kwargs["top_k"] == 33


@pytest.mark.asyncio
async def test_fallback_prefix_when_g1_empty(monkeypatch, pipeline_request):
    pubs = [Publication(doi=f"10.1/{i}", title=str(i)) for i in range(5)]

    async def mock_fetch(**kwargs):
        return pubs

    monkeypatch.setattr(
        "app.pipelines.topic_wide_pool_filter.fetch_publications_year_desc_for_request",
        mock_fetch,
    )
    filter_step = MagicMock()
    filter_step.run = AsyncMock(return_value=G1Result(filtered_publications=[], scores=None))
    outcome = await load_wide_pool_and_filter_by_subject(
        fetch_step=MagicMock(),
        format_step=MagicMock(),
        filter_step=filter_step,
        req=pipeline_request,
        topic="climate",
        pool_limit=100,
        g1_top_k=50,
        empty_evidence_fallback_head=2,
    )
    assert outcome.evidence_publications == pubs[:2]


@pytest.mark.asyncio
async def test_empty_evidence_when_no_fallback(monkeypatch, pipeline_request):
    pubs = [Publication(doi="10.1/a", title="A")]

    async def mock_fetch(**kwargs):
        return pubs

    monkeypatch.setattr(
        "app.pipelines.topic_wide_pool_filter.fetch_publications_year_desc_for_request",
        mock_fetch,
    )
    filter_step = MagicMock()
    filter_step.run = AsyncMock(return_value=G1Result(filtered_publications=[], scores=None))
    outcome = await load_wide_pool_and_filter_by_subject(
        fetch_step=MagicMock(),
        format_step=MagicMock(),
        filter_step=filter_step,
        req=pipeline_request,
        topic="climate",
        pool_limit=10,
        g1_top_k=50,
        empty_evidence_fallback_head=None,
    )
    assert outcome.evidence_publications == []
