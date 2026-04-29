# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import json
from contextlib import contextmanager
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.schemas.ai import EntityRef
from app.services.pipeline import _pub_blocks
from app.utils.budget import INPUT_BUDGET, data_budget, fit_publications, fit_ranked_lines, tokens


def entity(type_="person"):
    return EntityRef(id="test-id", type=type_, label="Test Entity")


def _sse_response(*payloads):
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
    chunks: list[str] = []
    async for chunk in stream.body_iterator:
        chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
    return "".join(chunks)


# Build a PipelineService with fully mocked repositories and AI service.
def _make_pipeline_service(
    *,
    collab_rows=None,
    collab_org_rows=None,
    related_org_rows=None,
    ext_collab_rows=None,
    person_pub_rows=None,
    org_pub_rows=None,
    person_org_rows=None,
    org_member_rows=None,
    abstracts=None,
    similar_docs=None,
):
    from app.services.pipeline import PipelineService

    repo = MagicMock()
    repo.get_person_collaborators_ranked.return_value = collab_rows or []
    repo.get_person_collab_organizations.return_value = collab_org_rows or []
    repo.get_org_related_orgs_ranked.return_value = related_org_rows or []
    repo.get_org_external_collaborators_ranked.return_value = ext_collab_rows or []
    repo.get_person_publications.return_value = person_pub_rows or []
    repo.get_org_publications.return_value = org_pub_rows or []
    repo.get_person_organizations.return_value = person_org_rows or []
    repo.get_org_members.return_value = org_member_rows or []

    publications_repo = MagicMock()
    publications_repo.find_abstracts_by_doi.return_value = abstracts or {}

    ai_service = MagicMock()
    ai_service.get_similar_publications = AsyncMock(return_value=similar_docs or [])
    ai_service.streaming_chat.return_value = StreamingResponse(iter([]), media_type="text/event-stream")

    return PipelineService(repo=repo, publications=publications_repo, ai=ai_service)


class TestTokens:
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
    def test_single_block(self):
        result = _pub_blocks(["DOI: 10.1/a\nTitle: A\nAbstract: X"])
        assert result == "Document [1]\nDOI: 10.1/a\nTitle: A\nAbstract: X"

    def test_multiple_blocks_numbered(self):
        result = _pub_blocks(["Block A", "Block B", "Block C"])
        assert "Document [1]" in result
        assert "Document [2]" in result
        assert "Document [3]" in result

    def test_blocks_separated_by_double_newline(self):
        result = _pub_blocks(["A", "B"])
        assert result == "Document [1]\nA\n\nDocument [2]\nB"

    def test_empty_input(self):
        assert _pub_blocks([]) == ""


class TestTopOrganizationsContext:
    @pytest.mark.asyncio
    async def test_person_entity(self):
        service = _make_pipeline_service(
            collab_org_rows=[
                {"name": "MIT", "sharedPubs": 10},
                {"name": "Stanford", "sharedPubs": 5},
            ]
        )
        result = await service.top_organizations_context(entity("person"), "What organizations?")
        assert "MIT" in result
        assert "Stanford" in result
        assert "10" in result

    @pytest.mark.asyncio
    async def test_person_entity_no_orgs(self):
        service = _make_pipeline_service(collab_org_rows=[])
        result = await service.top_organizations_context(entity("person"), "What organizations?")
        assert "No collaborating organizations found." in result

    @pytest.mark.asyncio
    async def test_org_entity(self):
        service = _make_pipeline_service(related_org_rows=[{"name": "Partner Org", "sharedMembers": 3}])
        result = await service.top_organizations_context(entity("organization"), "Related orgs?")
        assert "Partner Org" in result
        assert "3" in result


class TestTopCollaboratorsContext:
    @pytest.mark.asyncio
    async def test_person_entity(self):
        service = _make_pipeline_service(
            collab_rows=[
                {"rawName": "Doe, Jane", "sharedPubs": 7},
                {"rawName": "Smith, John", "sharedPubs": 3},
            ]
        )
        result = await service.top_collaborators_context(entity("person"), "Who are the collaborators?")
        assert "Doe, Jane" in result
        assert "Smith, John" in result

    @pytest.mark.asyncio
    async def test_person_entity_no_collabs(self):
        service = _make_pipeline_service(collab_rows=[])
        result = await service.top_collaborators_context(entity("person"), "Who?")
        assert "No collaborators found." in result

    @pytest.mark.asyncio
    async def test_org_entity(self):
        service = _make_pipeline_service(
            ext_collab_rows=[
                {"rawName": "Alice, A.", "sharedPubs": 9},
                {"rawName": "Bob, B.", "sharedPubs": 4},
            ]
        )
        result = await service.top_collaborators_context(entity("organization"), "Who are the top collaborators?")
        assert "Alice" in result
        assert "Bob" in result
        assert "9" in result

    @pytest.mark.asyncio
    async def test_org_entity_no_collabs(self):
        service = _make_pipeline_service(ext_collab_rows=[])
        result = await service.top_collaborators_context(entity("organization"), "Who?")
        assert "No external collaborators found." in result


class TestRecentPublicationsContext:
    @pytest.mark.asyncio
    async def test_returns_publications_with_abstracts(self):
        service = _make_pipeline_service(
            person_pub_rows=[
                {
                    "doi": "10.1/a",
                    "title": "Test Paper",
                    "year": 2024,
                    "category": "article",
                    "versions": None,
                }
            ],
            abstracts={"10.1/a": "This paper is about something interesting."},
        )
        result = await service.recent_publications_context(entity("person"), "Recent work?")
        assert "Test Paper" in result
        assert "This paper is about something interesting." in result

    @pytest.mark.asyncio
    async def test_no_publications(self):
        service = _make_pipeline_service(person_pub_rows=[])
        result = await service.recent_publications_context(entity("person"), "Recent work?")
        assert "No publications found." in result


class TestLlmPayload:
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


@pytest.fixture
def app():
    with patch("app.repositories.driver.startup"):
        with patch("app.repositories.driver.shutdown"):
            from app.main import app as fastapi_app
            from app.repositories.driver import get_driver

            fastapi_app.dependency_overrides[get_driver] = lambda: MagicMock()
            yield fastapi_app
            fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


ENTITY_PAYLOAD = {"id": "test-id", "type": "person", "label": "Test Person"}
ORG_ENTITY_PAYLOAD = {"id": "test-org-id", "type": "organization", "label": "Test Organization"}


# Return a mock PipelineService for DI override.
def _mock_pipeline_service_dep(system_prompt="sys"):
    mock = MagicMock()
    mock.executive_summary_context = AsyncMock(return_value=system_prompt)
    mock.layman_summary_context = AsyncMock(return_value=system_prompt)
    mock.cv_context = AsyncMock(return_value=system_prompt)
    mock.top_organizations_context = AsyncMock(return_value=system_prompt)
    mock.top_collaborators_context = AsyncMock(return_value=system_prompt)
    mock.recent_publications_context = AsyncMock(return_value=system_prompt)
    mock.stream.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
    mock.stream_two_phase.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
    return mock


# Override PipelineService DI with a mock, then restore.
@contextmanager
def _override_pipeline_dep(app, mock=None):
    from app.services.pipeline import PipelineService

    if mock is None:
        mock = _mock_pipeline_service_dep()
    app.dependency_overrides[PipelineService] = lambda: mock
    try:
        yield mock
    finally:
        app.dependency_overrides.pop(PipelineService, None)


class TestPipelineEndpointValidation:
    def test_unknown_prompt_type_returns_404(self, client):
        resp = client.post("/pipeline/unknownType", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code == 404

    def test_missing_entity_returns_422(self, client):
        resp = client.post("/pipeline/executiveSummary", json={})
        assert resp.status_code == 422

    def test_invalid_entity_type_returns_422(self, client):
        bad_entity = {"id": "x", "type": "robot", "label": "R2D2"}
        resp = client.post("/pipeline/executiveSummary", json={"entity": bad_entity})
        assert resp.status_code == 422

    def test_cv_for_organization_returns_400(self, client):
        resp = client.post("/pipeline/cv", json={"entity": ORG_ENTITY_PAYLOAD})
        assert resp.status_code == 400
        assert resp.json()["detail"] == "CV pipeline is only available for person entities"

    @pytest.mark.parametrize(
        "prompt_type", ["executiveSummary", "laymanSummary", "topOrganizations", "topCollaborators", "recentPublications", "cv"]
    )
    def test_all_valid_types_accepted(self, client, app, prompt_type):
        with _override_pipeline_dep(app):
            resp = client.post(f"/pipeline/{prompt_type}", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code != 404

    def test_context_failure_returns_503(self, client, app):
        from app.services.pipeline import PipelineService

        mock = MagicMock(spec=PipelineService)
        mock.executive_summary_context = AsyncMock(side_effect=RuntimeError("db down"))
        with _override_pipeline_dep(app, mock=mock):
            resp = client.post("/pipeline/executiveSummary", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code == 503

    def test_ollama_error_does_not_leak_internals(self, client, app):
        mock = _mock_pipeline_service_dep()
        mock.stream_two_phase.return_value = _sse_response({"error": "AI service unavailable"})

        with _override_pipeline_dep(app, mock=mock):
            resp = client.post("/pipeline/executiveSummary", json={"entity": ENTITY_PAYLOAD})
        assert "internal-host" not in resp.text
        assert "11434" not in resp.text
        assert "AI service unavailable" in resp.text

    def test_pipeline_uses_two_phase_stream(self, client, app):
        mock = _mock_pipeline_service_dep()
        mock.stream_two_phase.return_value = _sse_response({"token": "hello"})

        with _override_pipeline_dep(app, mock=mock):
            resp = client.post("/pipeline/executiveSummary", json={"entity": ENTITY_PAYLOAD})
        assert "hello" in resp.text
        mock.stream_two_phase.assert_called_once()
        call_args = mock.stream_two_phase.call_args
        assert call_args.args[0] == "sys"
        assert call_args.args[2] == "en"
        mock.stream.assert_not_called()

    @pytest.mark.parametrize(
        "prompt_type,expected_method",
        [
            ("executiveSummary", "executive_summary_context"),
            ("laymanSummary", "layman_summary_context"),
            ("cv", "cv_context"),
            ("topOrganizations", "top_organizations_context"),
            ("topCollaborators", "top_collaborators_context"),
            ("recentPublications", "recent_publications_context"),
        ],
    )
    def test_correct_context_function_called(self, client, app, prompt_type, expected_method):
        with _override_pipeline_dep(app) as mock:
            client.post(f"/pipeline/{prompt_type}", json={"entity": ENTITY_PAYLOAD})

        all_methods = [
            "executive_summary_context",
            "layman_summary_context",
            "cv_context",
            "top_organizations_context",
            "top_collaborators_context",
            "recent_publications_context",
        ]
        getattr(mock, expected_method).assert_called_once()
        for method_name in all_methods:
            if method_name != expected_method:
                getattr(mock, method_name).assert_not_called()


class TestTwoPhaseStreaming:
    @pytest.mark.asyncio
    async def test_malformed_sse_line_is_skipped(self):
        from app.services.pipeline import PipelineService

        ai = MagicMock()
        ai.streaming_chat.side_effect = [
            _sse_response("not-valid-json", {"token": "hello"}),
            _sse_response({"token": "summary"}),
        ]
        service = PipelineService(repo=MagicMock(), publications=MagicMock(), ai=ai)

        response = service.stream_two_phase("FULL SYSTEM PROMPT", "user prompt", "en")
        text = await _collect_stream_text(response)

        assert "hello" in text
        assert "summary" in text
        assert '"phase_change": true' in text.lower()

    @pytest.mark.asyncio
    async def test_summary_call_uses_small_language_specific_prompt(self):
        from app.prompts import get_summary_system_prompt
        from app.services.pipeline import PipelineService, SUMMARY_MAX_TOKENS

        ai = MagicMock()
        ai.streaming_chat.side_effect = [
            _sse_response({"token": "volledig antwoord"}),
            _sse_response({"token": "samenvatting"}),
        ]
        service = PipelineService(repo=MagicMock(), publications=MagicMock(), ai=ai)

        response = service.stream_two_phase("FULL SYSTEM PROMPT", "gebruiker prompt", "nl")
        await _collect_stream_text(response)

        first_payload = ai.streaming_chat.call_args_list[0].args[0]
        second_payload = ai.streaming_chat.call_args_list[1].args[0]

        assert first_payload["messages"][0]["content"] == "FULL SYSTEM PROMPT"
        assert second_payload["messages"][0]["content"] == get_summary_system_prompt("nl")
        assert second_payload["messages"][0]["content"] != "FULL SYSTEM PROMPT"
        assert second_payload["messages"][1]["content"] == "volledig antwoord"
        assert second_payload["options"]["num_predict"] == SUMMARY_MAX_TOKENS
