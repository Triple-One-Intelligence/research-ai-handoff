# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared fixtures and helpers for pipeline unit tests."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.responses import StreamingResponse

from app.schemas.ai import EntityRef


def make_entity(entity_type: str = "person", label: str = "Test Entity") -> EntityRef:
    """Build a stock `EntityRef` for tests that don't care about the id."""
    return EntityRef(id="test-id", type=entity_type, label=label)


def sse_response(*payloads) -> StreamingResponse:
    """Construct a fake SSE StreamingResponse out of a list of payloads.

    `[DONE]` is appended automatically when missing so callers don't have to
    remember the sentinel. Mirrors the helper in `tests/unit/test_pipelines.py`.
    """
    chunks: list[str] = []
    for payload in payloads:
        if payload == "[DONE]":
            chunks.append("data: [DONE]\n\n")
        elif isinstance(payload, str):
            chunks.append(f"data: {payload}\n\n")
        else:
            chunks.append(f"data: {json.dumps(payload)}\n\n")
    if not payloads or payloads[-1] != "[DONE]":
        chunks.append("data: [DONE]\n\n")
    return StreamingResponse(iter(chunks), media_type="text/event-stream")


async def collect_stream_text(stream: StreamingResponse) -> str:
    """Drain a StreamingResponse body into a single string (for assertions)."""
    chunks: list[str] = []
    async for chunk in stream.body_iterator:
        chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
    return "".join(chunks)


@pytest.fixture
def mock_connections() -> MagicMock:
    """Mock `ConnectionsRepository` with all repository methods stubbed to `[]`."""
    repo = MagicMock()
    repo.get_person_publications.return_value = []
    # Profile feeds a Pydantic dict field; a bare MagicMock fails validation.
    repo.get_person_profile.return_value = {}
    repo.get_org_publications.return_value = []
    repo.get_person_organizations.return_value = []
    repo.get_org_related_orgs.return_value = []
    repo.get_org_members.return_value = []
    repo.get_person_collaborators_ranked.return_value = []
    repo.get_person_collab_organizations.return_value = []
    repo.get_org_related_orgs_ranked.return_value = []
    repo.get_org_external_collaborators_ranked.return_value = []
    repo.get_person_own_org_values.return_value = []
    repo.get_person_ids_in_own_orgs.return_value = set()
    repo.get_entity_top_topics.return_value = []
    repo.get_recent_outputs_by_canonical_topic.return_value = []
    repo.get_external_partners_for_outputs.return_value = []
    return repo


@pytest.fixture
def mock_publications_repo() -> MagicMock:
    """Mock `PublicationsRepository` with empty defaults for abstract / vector lookups."""
    repo = MagicMock()
    repo.find_abstracts_by_doi.return_value = {}
    repo.find_similar_by_vector.return_value = []
    repo.find_similar_by_vector_global.return_value = []
    repo.find_author_roots_for_dois.return_value = []
    return repo


@pytest.fixture
def mock_ai_service() -> MagicMock:
    """Mock `AIService` with awaitable defaults so steps can `await` results."""
    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=[])
    ai.generate_hypothetical_document = AsyncMock(return_value="hypothetical abstract")
    ai.complete_chat = AsyncMock(return_value="[]")
    ai.embed = AsyncMock(return_value=[0.01] * 1024)
    ai.streaming_chat.return_value = sse_response({"token": "x"})
    return ai
