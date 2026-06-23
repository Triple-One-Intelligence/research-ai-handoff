# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for pipeline utilities, prompt builders, HTTP pipeline endpoint, and streaming."""

import json
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.recent import RecentPublicationsPipeline
from app.pipelines.pipelines.top_collaborators import TopCollaboratorsPipeline
from app.pipelines.pipelines.top_orgs import TopOrganizationsPipeline
from app.prompts import PipelineName
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository
from app.schemas.ai import EntityRef, PipelineRequest
from app.services.ai import AIService
from app.utils.budget import INPUT_BUDGET, data_budget, fit_publications, fit_ranked_lines, tokens
from app.utils.pipeline_prompt_formatting import (
    build_pipeline_user_message,
    format_numbered_document_blocks,
    format_publication_entry,
    format_ranked_section_header,
    resolve_abstract_for_publication,
)


def entity(type_="person"):
    """Build a minimal ``EntityRef`` for unit tests."""
    return EntityRef(id="test-id", type=type_, label="Test Entity")


def _sse_response(*payloads):
    """Build a minimal SSE ``StreamingResponse`` for tests."""
    chunks = []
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


async def _collect_stream_text(stream: StreamingResponse) -> str:
    """Drain a ``StreamingResponse`` body into a single string."""
    chunks: list[str] = []
    async for chunk in stream.body_iterator:
        chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
    return "".join(chunks)


@pytest.fixture
def app():
    """FastAPI app with Neo4j lifecycle patched out for unit tests."""
    with patch("app.repositories.driver.startup"):
        with patch("app.repositories.driver.shutdown"):
            from app.main import app as fastapi_app
            from app.repositories.driver import get_driver

            fastapi_app.dependency_overrides[get_driver] = lambda: MagicMock()
            yield fastapi_app
            fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    """HTTP client bound to the patched app."""
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


ENTITY_PAYLOAD = {"id": "test-id", "type": "person", "label": "Test Person"}
ORG_ENTITY_PAYLOAD = {"id": "test-org-id", "type": "organization", "label": "Test Organization"}


@contextmanager
def _override_pipeline_dependencies(app, *, connections=None, publications=None, ai=None):
    """Install mock repositories and ``AIService`` for the streaming pipeline router."""
    c = connections or MagicMock()
    # Profile feeds a Pydantic dict field; a bare MagicMock fails validation.
    if isinstance(c.get_person_profile.return_value, MagicMock):
        c.get_person_profile.return_value = {}
    p = publications or MagicMock()
    a = ai or MagicMock()
    app.dependency_overrides[ConnectionsRepository] = lambda: c
    app.dependency_overrides[PublicationsRepository] = lambda: p
    app.dependency_overrides[AIService] = lambda: a
    try:
        yield c, p, a
    finally:
        app.dependency_overrides.pop(ConnectionsRepository, None)
        app.dependency_overrides.pop(PublicationsRepository, None)
        app.dependency_overrides.pop(AIService, None)


def _default_ai_mock():
    """``AIService`` mock suitable for most pipeline smoke tests."""
    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=[])
    ai.generate_hypothetical_document = AsyncMock(return_value="hypothetical abstract")
    ai.streaming_chat.return_value = _sse_response({"token": "ok"})
    return ai


class TestTokens:
    """Character-budget token estimator used across budgeting helpers."""

    def test_empty_string(self):
        assert tokens("") == 0

    def test_approximation(self):
        assert tokens("abcd") == 1
        assert tokens("abcdefgh") == 2

    def test_remainder_truncated(self):
        assert tokens("abcde") == 1

    def test_long_text(self):
        text = "word " * 100  # 500 chars
        assert tokens(text) == 125


class TestFitRankedLines:
    """Ranked-line fitting for top-N style prompts."""

    def test_all_fit(self):
        lines = ["1. Alpha", "2. Beta", "3. Gamma"]
        result = fit_ranked_lines(lines, budget=1000)
        assert result == lines

    def test_empty_input(self):
        assert fit_ranked_lines([], budget=1000) == []

    def test_zero_budget(self):
        assert fit_ranked_lines(["1. Alpha"], budget=0) == []

    def test_trims_from_bottom(self):
        lines = ["1. First", "2. Second", "3. Third"]
        result = fit_ranked_lines(lines, budget=4)
        assert result[0] == "1. First"
        assert "3. Third" not in result

    def test_exact_fit(self):
        line = "a" * 4  # exactly 1 token
        result = fit_ranked_lines([line], budget=1)
        assert result == [line]

    def test_one_over_budget(self):
        line = "a" * 8  # 2 tokens
        result = fit_ranked_lines([line], budget=1)
        assert result == []


class TestFitPublications:
    """Publication block fitting under a token budget."""

    def _pub(self, title="Title", abstract="Abstract text here."):
        core = f"DOI: 10.1/test\nTitle: {title}"
        return (core, f"Abstract: {abstract}")

    def test_all_fit(self):
        pubs = [self._pub("Paper A"), self._pub("Paper B")]
        result = fit_publications(pubs, budget=10000)
        assert len(result) == 2
        assert "Abstract" in result[0]

    def test_empty_input(self):
        assert fit_publications([], budget=1000) == []

    def test_zero_budget(self):
        assert fit_publications([self._pub()], budget=0) == []

    def test_negative_budget(self):
        assert fit_publications([self._pub()], budget=-1) == []

    def test_stage1_strips_abstracts_from_tail(self):
        long_abstract = "x" * 400  # 100 tokens each
        pubs = [
            ("DOI: 10.1/a\nTitle: A", f"Abstract: {long_abstract}"),
            ("DOI: 10.1/b\nTitle: B", f"Abstract: {long_abstract}"),
            ("DOI: 10.1/c\nTitle: C", f"Abstract: {long_abstract}"),
        ]
        budget = tokens("DOI: 10.1/a\nTitle: A") * 3 + 110
        result = fit_publications(pubs, budget=budget)
        assert len(result) >= 1
        assert "Abstract" in result[0]
        if len(result) == 3:
            assert "Abstract" not in result[-1]

    def test_stage2_drops_from_tail(self):
        long_core = "x" * 400  # 100 tokens
        pubs = [(long_core, ""), (long_core, ""), (long_core, "")]
        budget = tokens(long_core) + 5
        result = fit_publications(pubs, budget=budget)
        assert len(result) == 1

    def test_preserves_order(self):
        pubs = [
            ("DOI: 10.1/first\nTitle: First", "Abstract: First abstract."),
            ("DOI: 10.1/second\nTitle: Second", "Abstract: Second abstract."),
        ]
        result = fit_publications(pubs, budget=10000)
        assert "First" in result[0]
        assert "Second" in result[1]

    def test_pub_without_abstract(self):
        pubs = [("DOI: 10.1/test\nTitle: Paper", "")]
        result = fit_publications(pubs, budget=1000)
        assert len(result) == 1
        assert "Abstract:" not in result[0]


class TestDataBudget:
    """Entity-aware data budget for pipeline prompts."""

    def test_budget_less_than_input_budget(self):
        e = entity()
        budget = data_budget(e, "Tell me about their research.")
        assert budget < INPUT_BUDGET
        assert budget > 0

    def test_longer_prompt_reduces_budget(self):
        e = entity()
        short = data_budget(e, "Hi")
        long = data_budget(e, "x" * 1000)
        assert long < short

    def test_person_vs_org_same_label(self):
        person_budget = data_budget(entity("person"), "test")
        org_budget = data_budget(entity("organization"), "test")
        assert person_budget > 0
        assert org_budget > 0


class TestPubBlocks:
    """Numbered document block formatting."""

    def test_single_block(self):
        result = format_numbered_document_blocks(["DOI: 10.1/a\nTitle: A\nAbstract: X"])
        assert result == "Document [1]\nDOI: 10.1/a\nTitle: A\nAbstract: X"

    def test_multiple_blocks_numbered(self):
        result = format_numbered_document_blocks(["Block A", "Block B", "Block C"])
        assert "Document [1]" in result
        assert "Document [2]" in result
        assert "Document [3]" in result

    def test_blocks_separated_by_double_newline(self):
        result = format_numbered_document_blocks(["A", "B"])
        assert result == "Document [1]\nA\n\nDocument [2]\nB"

    def test_empty_input(self):
        assert format_numbered_document_blocks([]) == ""


class TestTopOrganizationsContext:
    """``TopOrganizationsPipeline`` builds the ranked-organisation user prompt."""

    @pytest.mark.asyncio
    async def test_person_entity(self):
        repo = MagicMock()
        repo.get_person_collab_organizations.return_value = [
            {"name": "MIT", "sharedPubs": 10},
            {"name": "Stanford", "sharedPubs": 5},
        ]
        publications_repo = MagicMock()
        ai = _default_ai_mock()
        pipeline = TopOrganizationsPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "MIT" in result
        assert "Stanford" in result
        assert "10" in result

    @pytest.mark.asyncio
    async def test_person_entity_no_orgs(self):
        repo = MagicMock()
        repo.get_person_collab_organizations.return_value = []
        pipeline = TopOrganizationsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "No collaborating organizations found." in result

    @pytest.mark.asyncio
    async def test_org_entity(self):
        repo = MagicMock()
        repo.get_org_related_orgs_ranked.return_value = [{"name": "Partner Org", "sharedMembers": 3}]
        pipeline = TopOrganizationsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("organization"), language="en"), state
        )
        assert "Partner Org" in result
        assert "3" in result


class TestTopCollaboratorsContext:
    """``TopCollaboratorsPipeline`` ranked collaborator prompt."""

    @pytest.mark.asyncio
    async def test_person_entity(self):
        repo = MagicMock()
        repo.get_person_collaborators_ranked.return_value = [
            {"rawName": "Doe, Jane", "sharedPubs": 7},
            {"rawName": "Smith, John", "sharedPubs": 3},
        ]
        pipeline = TopCollaboratorsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "Doe, Jane" in result
        assert "Smith, John" in result

    @pytest.mark.asyncio
    async def test_person_entity_no_collabs(self):
        repo = MagicMock()
        repo.get_person_collaborators_ranked.return_value = []
        pipeline = TopCollaboratorsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "No collaborators found." in result

    @pytest.mark.asyncio
    async def test_org_entity(self):
        repo = MagicMock()
        repo.get_org_external_collaborators_ranked.return_value = [
            {"rawName": "Alice, A.", "sharedPubs": 9},
            {"rawName": "Bob, B.", "sharedPubs": 4},
        ]
        pipeline = TopCollaboratorsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("organization"), language="en"), state
        )
        assert "Alice" in result
        assert "Bob" in result
        assert "9" in result

    @pytest.mark.asyncio
    async def test_org_entity_no_collabs(self):
        repo = MagicMock()
        repo.get_org_external_collaborators_ranked.return_value = []
        pipeline = TopCollaboratorsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("organization"), language="en"), state
        )
        assert "No external collaborators found." in result


class TestRecentPublicationsContext:
    """``RecentPublicationsPipeline`` chronological / vector paths."""

    @pytest.mark.asyncio
    async def test_returns_publications_with_abstracts(self):
        repo = MagicMock()
        repo.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Test Paper", "year": 2024, "category": "article", "versions": None}
        ]
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/a": "This paper is about something interesting.",
        }
        ai = _default_ai_mock()
        pipeline = RecentPublicationsPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "Test Paper" in result
        assert "This paper is about something interesting." in result

    @pytest.mark.asyncio
    async def test_no_publications(self):
        repo = MagicMock()
        repo.get_person_publications.return_value = []
        pipeline = RecentPublicationsPipeline(repo, MagicMock(), _default_ai_mock())
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en"), state
        )
        assert "No publications found." in result

    @pytest.mark.asyncio
    async def test_with_topic_uses_vector_search_when_matches_found(self):
        similar = [
            {
                "doi": "10.1/ml-1",
                "title": "ML Research",
                "year": 2023,
                "category": "article",
                "abstract": "About ML.",
                "score": 0.95,
            },
        ]
        repo = MagicMock()
        repo.get_person_publications.return_value = []
        publications_repo = MagicMock()
        ai = _default_ai_mock()
        ai.get_similar_publications = AsyncMock(return_value=similar)
        pipeline = RecentPublicationsPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en", topic="machine learning"), state
        )
        assert "ML Research" in result
        assert "No publications matching" not in result
        ai.get_similar_publications.assert_awaited_once()
        assert ai.get_similar_publications.call_args.args[0] == "machine learning"

    @pytest.mark.asyncio
    async def test_with_topic_no_match_falls_back_to_graph_and_adds_note(self):
        repo = MagicMock()
        repo.get_person_publications.return_value = [
            {
                "doi": "10.1/a",
                "title": "Unrelated Paper",
                "year": 2024,
                "category": "article",
                "versions": None,
            }
        ]
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {"10.1/a": "Abstract of unrelated paper."}
        ai = _default_ai_mock()
        ai.get_similar_publications = AsyncMock(return_value=[])
        pipeline = RecentPublicationsPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        result = await pipeline.build_user_prompt(
            PipelineRequest(entity=entity("person"), language="en", topic="quantum computing"), state
        )
        assert "Unrelated Paper" in result
        assert "INSTRUCTION: No publications matching the topic 'quantum computing'" in result


class TestLlmPayload:
    """Sanity checks for ``build_llm_payload`` structure."""

    def setup_method(self):
        from app.services.ai import build_llm_payload

        self._build = build_llm_payload

    def test_message_structure(self):
        payload = self._build("sys", "user")
        assert payload["messages"][0] == {"role": "system", "content": "sys"}
        assert payload["messages"][1] == {"role": "user", "content": "user"}

    def test_streaming_enabled(self):
        assert self._build("s", "u")["stream"] is True

    def test_num_ctx_passed(self):
        from app.config import settings

        payload = self._build("s", "u")
        assert payload["options"]["num_ctx"] == settings.CHAT_CONTEXT_WINDOW

    def test_num_predict_passed(self):
        from app.config import settings

        payload = self._build("s", "u")
        assert payload["options"]["num_predict"] == settings.CHAT_MAX_TOKENS

    def test_model_set(self):
        from app.config import settings

        assert self._build("s", "u")["model"] == settings.CHAT_MODEL


class TestPipelineEndpointValidation:
    """HTTP validation and streaming behaviour on ``POST /pipeline/{type}``."""

    def test_unknown_prompt_type_returns_422(self, client):
        resp = client.post("/pipeline/unknowntype", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code == 422

    def test_missing_entity_returns_422(self, client):
        resp = client.post("/pipeline/laymansummary", json={})
        assert resp.status_code == 422

    def test_invalid_entity_type_returns_422(self, client):
        bad_entity = {"id": "x", "type": "robot", "label": "R2D2"}
        resp = client.post("/pipeline/laymansummary", json={"entity": bad_entity})
        assert resp.status_code == 422

    def test_cv_for_organization_returns_400(self, client):
        resp = client.post("/pipeline/cv", json={"entity": ORG_ENTITY_PAYLOAD})
        assert resp.status_code == 400
        assert resp.json()["detail"] == "CV pipeline is only available for person entities"

    def test_topic_experts_for_person_returns_400(self, client):
        resp = client.post(
            "/pipeline/topicexperts",
            json={"entity": ENTITY_PAYLOAD, "topic": "machine learning"},
        )
        assert resp.status_code == 400

    def test_topic_experts_requires_non_empty_topic(self, client):
        resp = client.post(
            "/pipeline/topicexperts",
            json={"entity": ORG_ENTITY_PAYLOAD, "topic": "   "},
        )
        assert resp.status_code == 400

    @pytest.mark.parametrize("prompt_type", [m.value for m in PipelineName])
    def test_all_valid_types_accepted(self, client, app, prompt_type):
        """Every enum route returns 200 when registry pipelines are stubbed."""
        fake_pipeline = MagicMock()
        fake_pipeline.run = AsyncMock(return_value=_sse_response({"token": "x"}))

        def fake_registry(_c, _p, _a):
            return {name: fake_pipeline for name in PipelineName}

        with patch("app.routers.pipeline.build_registry", side_effect=fake_registry):
            body = {"entity": ENTITY_PAYLOAD}
            if prompt_type == PipelineName.topicExperts.value:
                body = {"entity": ORG_ENTITY_PAYLOAD, "topic": "machine learning"}
            resp = client.post(f"/pipeline/{prompt_type}", json=body)
        assert resp.status_code == 200

    def test_context_failure_returns_500(self, client, app):
        from app.pipelines.pipelines.layman import LaymanSummaryPipeline

        with patch.object(
            LaymanSummaryPipeline,
            "run",
            new=AsyncMock(side_effect=RuntimeError("db down")),
        ):
            with _override_pipeline_dependencies(app):
                resp = client.post("/pipeline/laymansummary", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code == 500

    def test_ollama_error_does_not_leak_internals(self, client, app):
        repo = MagicMock()
        repo.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "T", "year": 2022, "category": "article", "versions": None}
        ]
        repo.get_person_organizations.return_value = []
        repo.get_person_collaborators_ranked.return_value = []
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {"10.1/a": "Abstract text here."}
        ai = _default_ai_mock()
        ai.streaming_chat.return_value = _sse_response({"error": "AI service unavailable"})
        with _override_pipeline_dependencies(app, connections=repo, publications=publications_repo, ai=ai):
            resp = client.post("/pipeline/laymansummary", json={"entity": ENTITY_PAYLOAD})
        assert "internal-host" not in resp.text
        assert "11434" not in resp.text
        assert "AI service unavailable" in resp.text

    def test_pipeline_streams_tokens(self, client, app):
        """End-to-end smoke: pipeline path returns token frames from ``AIService.streaming_chat``."""
        repo = MagicMock()
        repo.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "T", "year": 2022, "category": "article", "versions": None}
        ]
        repo.get_person_organizations.return_value = []
        repo.get_person_collaborators_ranked.return_value = []
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {"10.1/a": "Abstract text here."}
        ai = _default_ai_mock()
        ai.streaming_chat.return_value = _sse_response({"token": "hello"})
        with _override_pipeline_dependencies(app, connections=repo, publications=publications_repo, ai=ai):
            resp = client.post("/pipeline/laymansummary", json={"entity": ENTITY_PAYLOAD})
        assert "hello" in resp.text


class TestTwoPhaseStreaming:
    """``StreamTwoPhaseLlmResponse`` SSE contract (replaces legacy service tests)."""

    @pytest.mark.asyncio
    async def test_malformed_sse_line_is_skipped(self):
        from app.pipelines.steps.f_llm import StreamTwoPhaseLlmResponse

        ai = MagicMock()
        ai.streaming_chat.side_effect = [
            _sse_response("not-valid-json", {"token": "hello"}),
            _sse_response({"token": "summary"}),
        ]
        step = StreamTwoPhaseLlmResponse(ai)
        response = await step.run(
            system_prompt="FULL SYSTEM PROMPT",
            user_prompt="user prompt",
            language="en",
            llm_options={},
            initial_event=None,
            sources_event=None,
            request_start=None,
            include_summary=True,
        )
        text = await _collect_stream_text(response)
        assert "hello" in text
        assert "summary" in text
        assert '"phase_change": true' in text.lower()

    @pytest.mark.asyncio
    async def test_summary_call_uses_condensed_system_prompt(self):
        from app.pipelines.constants import SUMMARY_MAX_TOKENS
        from app.pipelines.steps.f_llm import StreamTwoPhaseLlmResponse
        from app.prompts import SUMMARY_SYSTEM_PROMPT_DEFAULT

        ai = MagicMock()
        ai.streaming_chat.side_effect = [
            _sse_response({"token": "volledig antwoord"}),
            _sse_response({"token": "samenvatting"}),
        ]
        step = StreamTwoPhaseLlmResponse(ai)
        response = await step.run(
            system_prompt="FULL SYSTEM PROMPT",
            user_prompt="gebruiker prompt",
            language="nl",
            llm_options={},
            initial_event=None,
            sources_event=None,
            request_start=None,
            include_summary=True,
        )
        await _collect_stream_text(response)
        first_payload = ai.streaming_chat.call_args_list[0].args[0]
        second_payload = ai.streaming_chat.call_args_list[1].args[0]
        assert first_payload["messages"][0]["content"] == "FULL SYSTEM PROMPT"
        assert second_payload["messages"][0]["content"] == SUMMARY_SYSTEM_PROMPT_DEFAULT
        assert second_payload["messages"][1]["content"] == "volledig antwoord"
        assert second_payload["options"]["num_predict"] == SUMMARY_MAX_TOKENS

    @pytest.mark.asyncio
    async def test_include_summary_false_skips_phase_two(self):
        from app.pipelines.steps.f_llm import StreamTwoPhaseLlmResponse

        ai = MagicMock()
        ai.streaming_chat.side_effect = [
            _sse_response({"token": "answer"}),
            _sse_response({"token": "should-not-appear"}),
        ]
        step = StreamTwoPhaseLlmResponse(ai)
        response = await step.run(
            system_prompt="FULL SYSTEM PROMPT",
            user_prompt="user prompt",
            language="en",
            llm_options={},
            initial_event=None,
            sources_event=None,
            request_start=None,
            include_summary=False,
        )
        text = await _collect_stream_text(response)
        assert "answer" in text
        assert "phase_change" not in text
        assert "should-not-appear" not in text
        assert "[DONE]" in text
        assert ai.streaming_chat.call_count == 1


class TestBuild:
    """``build_pipeline_user_message`` joins entity context, sections, and language clause."""

    def test_includes_entity_context(self):
        e = entity()
        result = build_pipeline_user_message(e, "Tell me about research.")
        assert e.context_text() in result

    def test_includes_pipeline_prompt(self):
        result = build_pipeline_user_message(entity(), "Write a summary.")
        assert "Write a summary." in result

    def test_includes_language_prompt(self):
        result = build_pipeline_user_message(entity(), "prompt", "nl")
        assert "dutch" in result.lower()

    def test_default_language_is_english(self):
        result = build_pipeline_user_message(entity(), "prompt")
        assert "english" in result.lower()

    def test_filters_out_none_sections(self):
        result = build_pipeline_user_message(entity(), "prompt", "en", "section1", None, "section3")
        assert "section1" in result
        assert "section3" in result

    def test_filters_out_empty_sections(self):
        result = build_pipeline_user_message(entity(), "prompt", "en", "section1", "", "section3")
        assert "section1" in result
        assert "section3" in result


class TestRankedHeader:
    """Ranked-section header line for SYSTEM_PROMPT_RANKED pipelines."""

    def test_singular_entry(self):
        assert format_ranked_section_header("Organizations", 1) == "Organizations (complete list: 1 entry)"

    def test_plural_entries(self):
        assert format_ranked_section_header("Organizations", 5) == "Organizations (complete list: 5 entries)"

    def test_zero_entries(self):
        result = format_ranked_section_header("Collaborators", 0)
        assert "0 entries" in result


class TestPubEntry:
    """Publication (core, abstract) tuple formatting."""

    def test_basic_entry(self):
        core, abstract = format_publication_entry("10.1/test", "Paper Title", 2024, "article", "Some abstract.")
        assert "DOI: 10.1/test" in core
        assert "Title: Paper Title" in core
        assert "Year: 2024" in core
        assert "Category: article" in core
        assert abstract == "Abstract: Some abstract."

    def test_missing_title_omitted(self):
        core, _ = format_publication_entry("10.1/test", None, 2024, "article", "")
        assert "Title:" not in core

    def test_missing_year_omitted(self):
        core, _ = format_publication_entry("10.1/test", "T", None, "article", "")
        assert "Year:" not in core

    def test_missing_category_omitted(self):
        core, _ = format_publication_entry("10.1/test", "T", 2024, None, "")
        assert "Category:" not in core

    def test_authors_included_when_provided(self):
        core, _ = format_publication_entry(
            "10.1/test", "T", 2024, "article", "", authors=["A", "B"]
        )
        assert core.endswith("Authors: A; B")

    def test_empty_abstract_returns_empty_string(self):
        _, abstract = format_publication_entry("10.1/test", "T", 2024, "article", "")
        assert abstract == ""

    def test_long_abstract_is_truncated(self):
        long_text = "word " * 300  # 1500 chars
        _, abstract = format_publication_entry("10.1/test", "T", 2024, "article", long_text)
        assert len(abstract) < 900
        assert abstract.endswith("…")


class TestFindAbstract:
    """Abstract resolution across merged DOI versions."""

    class _Pub:
        def __init__(self, doi, versions=None):
            self.doi = doi
            self.versions = versions

    def test_finds_by_primary_doi(self):
        pub = self._Pub("10.1/a")
        assert resolve_abstract_for_publication(pub, {"10.1/a": "Abstract A"}) == "Abstract A"

    def test_finds_by_version_doi(self):
        pub = self._Pub("10.1/a", versions=[{"doi": "10.1/v1"}])
        assert resolve_abstract_for_publication(pub, {"10.1/v1": "Version abstract"}) == "Version abstract"

    def test_returns_empty_when_not_found(self):
        pub = self._Pub("10.1/a")
        assert resolve_abstract_for_publication(pub, {"10.1/other": "Nope"}) == ""

    def test_primary_doi_preferred_over_version(self):
        pub = self._Pub("10.1/a", versions=[{"doi": "10.1/v1"}])
        abstracts = {"10.1/a": "Primary", "10.1/v1": "Version"}
        assert resolve_abstract_for_publication(pub, abstracts) == "Primary"

    def test_none_versions_handled(self):
        pub = self._Pub("10.1/a", versions=None)
        assert resolve_abstract_for_publication(pub, {}) == ""


class TestPipelineRequestTopicValidation:
    """Pydantic rejects oversized topic strings before the pipeline runs."""

    def test_topic_max_length_enforced(self, client):
        resp = client.post(
            "/pipeline/laymansummary",
            json={"entity": ENTITY_PAYLOAD, "topic": "x" * 201},
        )
        assert resp.status_code == 422
