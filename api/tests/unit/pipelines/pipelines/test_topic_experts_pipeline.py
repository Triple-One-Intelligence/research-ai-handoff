# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``TopicExpertsPipeline`` SSE framing (sources, entity_mentions, token; no topic_experts)."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.topic_experts import TopicExpertsPipeline
from app.schemas.ai import EntityRef, PipelineRequest


@pytest.mark.asyncio
async def test_topic_experts_stream_emits_sources_entity_mentions_token_then_done():
    """When vector returns no DOIs, stream still sends sources, mentions, prose token, and [DONE]."""
    connections = MagicMock()
    connections.get_org_publications.return_value = []

    publications = MagicMock()

    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=[])

    pipeline = TopicExpertsPipeline(connections, publications, ai)
    req = PipelineRequest(
        entity=EntityRef(id="org-1", type="organization", label="Lab"),
        language="en",
        topic="  quantum  ",
    )
    state = PipelineRunState(request_start=0.0)
    resp = await pipeline.run(req, state)
    body = ""
    async for chunk in resp.body_iterator:
        body += chunk.decode("utf-8") if isinstance(chunk, (bytes, bytearray)) else chunk
    assert "topic_experts" not in body
    assert '"sources": []' in body
    assert '"entity_mentions": []' in body
    assert "[DONE]" in body
    token_line = [ln for ln in body.split("\n") if '"token":' in ln and ln.startswith("data: ")][0]
    token_payload = json.loads(token_line[6:])
    assert "topic" in token_payload["token"].lower() or "publications" in token_payload["token"].lower()
