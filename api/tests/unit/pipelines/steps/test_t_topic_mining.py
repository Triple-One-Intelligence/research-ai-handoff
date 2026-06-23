# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Unit tests for T1/T2 topic-mining pipeline steps."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.pipelines.steps.t_topic_mining import (
    ExtractTopicsFromPublicationBatches,
    RankResearchTopicsFromExtractions,
)
from app.utils.topic_mining import PublicationTopicInput


class TestExtractTopicsFromPublicationBatches:
    @pytest.mark.asyncio
    async def test_merges_batch_results(self):
        ai = MagicMock()
        ai.complete_chat = AsyncMock(
            side_effect=[
                '[{"doc": 1, "topics": ["biology"]}]',
                '[{"doc": 2, "topics": ["chemistry"]}]',
            ]
        )
        step = ExtractTopicsFromPublicationBatches(ai)
        pubs = [
            PublicationTopicInput(doc_index=1, title="Bio paper", abstract=""),
            PublicationTopicInput(doc_index=2, title="Chem paper", abstract=""),
        ]
        result = await step.run(publications=pubs, batch_size=1)
        assert result == [(1, ["biology"]), (2, ["chemistry"])]
        assert ai.complete_chat.await_count == 2

    @pytest.mark.asyncio
    async def test_skips_failed_batch(self):
        ai = MagicMock()
        ai.complete_chat = AsyncMock(side_effect=RuntimeError("down"))
        step = ExtractTopicsFromPublicationBatches(ai)
        pubs = [PublicationTopicInput(doc_index=1, title="T", abstract="")]
        assert await step.run(publications=pubs) == []


class TestRankResearchTopicsFromExtractions:
    @pytest.mark.asyncio
    async def test_produces_ranked_lines_and_debug(self):
        ai = MagicMock()
        ai.embed = AsyncMock(
            side_effect=lambda text: [1.0, 0.0] if "bio" in text.lower() else [0.0, 1.0]
        )
        step = RankResearchTopicsFromExtractions(ai)
        extractions = [(1, ["biology"]), (2, ["biology"]), (3, ["physics"])]
        titles = {1: "Bio A", 2: "Bio B", 3: "Physics paper"}
        lines, debug, rows = await step.run(
            extractions=extractions,
            similarity_threshold=0.5,
            titles_by_doc_index=titles,
            min_publication_count=1,
        )
        assert lines[0].startswith("1. **biology** — 2 publications")
        assert 'examples: "Bio A"' in lines[0]
        assert debug["topic_canonical_count"] == 2
        assert rows[0].supporting_doc_indices == [1, 2]

    @pytest.mark.asyncio
    async def test_empty_extractions(self):
        ai = MagicMock()
        step = RankResearchTopicsFromExtractions(ai)
        lines, debug, rows = await step.run(extractions=[])
        assert lines == []
        assert debug["topic_raw_label_count"] == 0
        assert rows == []

    @pytest.mark.asyncio
    async def test_embeds_unique_labels_in_parallel(self):
        ai = MagicMock()
        active = 0
        peak = 0

        async def _embed(text: str) -> list[float]:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return [1.0, 0.0] if "a" in text.lower() else [0.0, 1.0]

        ai.embed = _embed
        step = RankResearchTopicsFromExtractions(ai)
        extractions = [(i, [f"topic {i}"]) for i in range(1, 9)]
        _lines, debug, _rows = await step.run(
            extractions=extractions,
            min_publication_count=1,
        )
        assert debug["topic_raw_label_count"] == 8
        assert peak > 1
