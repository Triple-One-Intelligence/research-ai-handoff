# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for HyDE generation, year-filter threading through the RAG pipeline,
and PIPELINE_DEBUG SSE event emission on the new DI-based architecture."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.schemas.ai import EntityRef, PipelineRequest


def _entity(type_="person"):
    return EntityRef(id="e1", type=type_, label="Alice Researcher")


def _service(http_client=None, publications=None):
    from app.services.ai import AIService

    return AIService(
        publications=publications or MagicMock(),
        http_client=http_client or MagicMock(),
    )


# The embed and HyDE caches are module-level state in app.services.ai. Clearing both
# before every test keeps cases independent: without this, a cache HIT from a prior
# test can bypass the patched _post mock and make assertions about call counts
# non-deterministic under different test orderings.
@pytest.fixture(autouse=True)
async def _clear_ai_caches():
    from app.services.ai import clear_embed_cache, clear_hyde_cache

    await clear_embed_cache()
    await clear_hyde_cache()
    yield
    await clear_embed_cache()
    await clear_hyde_cache()


# ---------------------------------------------------------------------------
# AIService.generate_hypothetical_document
# ---------------------------------------------------------------------------

class TestGenerateHypotheticalDocument:
    @pytest.mark.asyncio
    async def test_returns_generated_content(self):
        service = _service()
        with patch.object(service, "_post", new=AsyncMock(return_value={
            "message": {"content": "Hypothetical abstract about graph neural networks."}
        })):
            out = await service.generate_hypothetical_document("What is their work?", "en", _entity())
        assert "graph neural networks" in out

    @pytest.mark.asyncio
    async def test_falls_back_to_raw_prompt_on_empty_content(self):
        service = _service()
        with patch.object(service, "_post", new=AsyncMock(return_value={"message": {"content": ""}})):
            out = await service.generate_hypothetical_document("fallback prompt", "en", _entity())
        assert out == "fallback prompt"

    @pytest.mark.asyncio
    async def test_falls_back_to_raw_prompt_on_upstream_error(self):
        from app.exceptions import AIServiceConnectionError

        service = _service()
        with patch.object(service, "_post", new=AsyncMock(side_effect=AIServiceConnectionError("boom"))):
            out = await service.generate_hypothetical_document("original", "en", _entity())
        assert out == "original"

    @pytest.mark.asyncio
    async def test_context_titles_injected_into_system_prompt(self):
        service = _service()
        captured: dict = {}

        async def fake_post(url, payload):
            captured["payload"] = payload
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(
                "q", "en", _entity(), context_titles=["Deep learning for X", "Transformer survey"],
            )
        system = captured["payload"]["messages"][0]["content"]
        assert "Deep learning for X" in system
        assert "Transformer survey" in system

    @pytest.mark.asyncio
    async def test_context_titles_limited_to_five(self):
        service = _service()
        captured: dict = {}

        async def fake_post(url, payload):
            captured["payload"] = payload
            return {"message": {"content": "doc"}}

        titles = [f"Title {i}" for i in range(10)]
        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("q", "en", _entity(), context_titles=titles)

        system = captured["payload"]["messages"][0]["content"]
        for i in range(5):
            assert f"Title {i}" in system
        assert "Title 5" not in system
        assert "Title 9" not in system

    @pytest.mark.asyncio
    async def test_empty_context_titles_produces_no_context_block(self):
        service = _service()
        captured: dict = {}

        async def fake_post(url, payload):
            captured["payload"] = payload
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("q", "en", _entity(), context_titles=[])
        system = captured["payload"]["messages"][0]["content"]
        assert "recent publication titles" not in system

    @pytest.mark.asyncio
    async def test_uses_hyde_model_setting(self):
        service = _service()
        captured: dict = {}

        async def fake_post(url, payload):
            captured["payload"] = payload
            return {"message": {"content": "doc"}}

        with patch("app.services.ai.hyde_model", return_value="tiny-llm"), \
             patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("q", "en", _entity())
        assert captured["payload"]["model"] == "tiny-llm"


# ---------------------------------------------------------------------------
# AIService.get_similar_publications — HyDE passthrough, year filter, threshold
# ---------------------------------------------------------------------------

class TestGetSimilarPublications:
    @pytest.mark.asyncio
    async def test_drops_publications_outside_year_range(self):
        rows = [
            {"doi": "10/a", "title": "A", "year": 2019, "category": "article", "abstract": "x", "score": 0.9},
            {"doi": "10/b", "title": "B", "year": 2022, "category": "article", "abstract": "x", "score": 0.85},
            {"doi": "10/c", "title": "C", "year": 2025, "category": "article", "abstract": "x", "score": 0.8},
        ]
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = rows
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            out = await service.get_similar_publications(
                "q", "en", _entity(), top_k=10, year_from=2020, year_to=2024,
            )
        assert [p["doi"] for p in out] == ["10/b"]

    @pytest.mark.asyncio
    async def test_year_from_only(self):
        rows = [
            {"doi": "10/a", "title": "A", "year": 2010, "category": None, "abstract": None, "score": 0.9},
            {"doi": "10/b", "title": "B", "year": 2025, "category": None, "abstract": None, "score": 0.9},
        ]
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = rows
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            out = await service.get_similar_publications("q", "en", _entity(), top_k=10, year_from=2020)
        assert [p["doi"] for p in out] == ["10/b"]

    @pytest.mark.asyncio
    async def test_missing_year_excluded_when_filter_active(self):
        rows = [
            {"doi": "10/a", "title": "A", "year": None, "category": None, "abstract": None, "score": 0.9},
            {"doi": "10/b", "title": "B", "year": 2022, "category": None, "abstract": None, "score": 0.9},
        ]
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = rows
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            out = await service.get_similar_publications(
                "q", "en", _entity(), top_k=10, year_from=2020, year_to=2024,
            )
        assert [p["doi"] for p in out] == ["10/b"]

    @pytest.mark.asyncio
    async def test_hyde_text_overrides_internal_generation(self):
        rows = [{"doi": "10/a", "title": "A", "year": 2022, "category": None, "abstract": None, "score": 0.9}]
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = rows
        service = _service(publications=publications)
        with patch.object(service, "generate_hypothetical_document", new=AsyncMock()) as mock_hyde, \
             patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            out = await service.get_similar_publications(
                "q", "en", _entity(), top_k=10, use_hyde=True, hyde_text="pre-computed HyDE doc",
            )
        assert out and not mock_hyde.called

    @pytest.mark.asyncio
    async def test_similarity_threshold_drops_low_score(self):
        rows = [
            {"doi": "10/a", "title": "A", "year": 2022, "category": None, "abstract": None, "score": 0.9},
            {"doi": "10/b", "title": "B", "year": 2022, "category": None, "abstract": None, "score": 0.1},
        ]
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = rows
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            out = await service.get_similar_publications("q", "en", _entity(), top_k=10)
        assert [p["doi"] for p in out] == ["10/a"]

    @pytest.mark.asyncio
    async def test_overfetches_when_year_filter_active(self):
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = []
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            await service.get_similar_publications(
                "q", "en", _entity(), top_k=10, year_from=2020,
            )
        kwargs = publications.find_similar_by_vector.call_args.kwargs
        assert kwargs["fetch_limit"] > 10  # over-fetched

    @pytest.mark.asyncio
    async def test_uses_raw_prompt_when_no_hyde(self):
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = []
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])) as embed, \
             patch.object(service, "generate_hypothetical_document", new=AsyncMock()) as hyde:
            await service.get_similar_publications("raw prompt", "en", _entity(), top_k=10)
        embed.assert_awaited_once_with("raw prompt")
        assert not hyde.called


# ---------------------------------------------------------------------------
# PipelineRequest schema
# ---------------------------------------------------------------------------

class TestPipelineRequestSchema:
    def test_accepts_year_filters_and_topic(self):
        from app.schemas.ai import PipelineRequest

        req = PipelineRequest(
            entity=_entity(),
            publication_year_from=2020,
            publication_year_to=2024,
            topic="machine learning",
        )
        assert req.publication_year_from == 2020
        assert req.publication_year_to == 2024
        assert req.topic == "machine learning"

    def test_year_filters_and_topic_optional(self):
        from app.schemas.ai import PipelineRequest

        req = PipelineRequest(entity=_entity())
        assert req.publication_year_from is None
        assert req.publication_year_to is None
        assert req.topic is None
        assert req.language == "en"


# ---------------------------------------------------------------------------
# Debug sink (ContextVar-scoped; used by AIService and optional legacy sinks)
# ---------------------------------------------------------------------------

class TestDebugSink:
    def test_dbg_noop_without_sink(self):
        from app.services import pipeline_instrumentation as instr

        instr.record_debug("anything", {"x": 1})  # silent no-op — must not raise

    def test_dbg_populates_when_sink_set(self):
        from app.services import pipeline_instrumentation as instr

        sink: dict = {}
        tok = instr.set_debug_sink(sink)
        try:
            instr.record_debug("pipeline", "layman_summary")
            instr.record_debug("hyde_used", True)
        finally:
            instr.reset_debug_sink(tok)
        assert sink == {"pipeline": "layman_summary", "hyde_used": True}

    def test_dbg_scoped_by_contextvar(self):
        from app.services import pipeline_instrumentation as instr

        sink: dict = {}
        tok = instr.set_debug_sink(sink)
        instr.record_debug("a", 1)
        instr.reset_debug_sink(tok)
        instr.record_debug("b", 2)  # after reset → no-op
        assert sink == {"a": 1}


# ---------------------------------------------------------------------------
# Layman summary pipeline — graph vs vector debug flags (PipelineRunState)
# ---------------------------------------------------------------------------

class TestLaymanSummaryPipelineDebug:
    @pytest.mark.asyncio
    async def test_graph_first_path_populates_state_debug(self):
        from app.pipelines.base import PipelineRunState
        from app.pipelines.pipelines.layman import LaymanSummaryPipeline

        rows = [{"doi": f"10/{i}", "title": f"T{i}", "year": 2022, "category": "article"} for i in range(3)]
        repo = MagicMock()
        repo.get_person_publications.return_value = rows
        repo.get_person_organizations.return_value = []
        repo.get_person_collaborators_ranked.return_value = []
        repo.get_person_profile.return_value = {}
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {f"10/{i}": f"A{i}" for i in range(3)}
        ai = MagicMock()
        ai.get_similar_publications = AsyncMock(return_value=[])
        ai.generate_hypothetical_document = AsyncMock(return_value="hyde-doc")
        ai.streaming_chat.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
        pipeline = LaymanSummaryPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=_entity(), language="en", publication_year_from=2020, publication_year_to=2024),
            state,
        )
        assert state.debug["retrieval_strategy"] == "graph_first"
        assert state.debug["hyde_used"] is False
        assert state.debug["graph_pub_count"] == 3
        ai.get_similar_publications.assert_not_called()
        ai.generate_hypothetical_document.assert_not_called()

    @pytest.mark.asyncio
    async def test_topic_mined_path_populates_state_debug(self):
        from app.pipelines.base import PipelineRunState
        from app.pipelines.constants import GRAPH_FIRST_THRESHOLD
        from app.pipelines.pipelines.layman import LaymanSummaryPipeline

        pub_count = GRAPH_FIRST_THRESHOLD + 1
        rows = [
            {"doi": f"10/{i}", "title": f"Title {i}", "year": 2022, "category": "article"}
            for i in range(pub_count)
        ]
        repo = MagicMock()
        repo.get_person_publications.return_value = rows
        repo.get_person_organizations.return_value = []
        repo.get_person_collaborators_ranked.return_value = []
        repo.get_person_profile.return_value = {}
        # Topic mining sources canonical HAS_TOPIC themes from the graph
        # (get_entity_top_topics), not LLM extraction.
        repo.get_entity_top_topics.return_value = [
            {"topic": "biology", "n_outputs": 2, "relevance": 1.0,
             "dois": ["10/0", "10/1"]},
        ]
        publications_repo = MagicMock()
        publications_repo.find_abstracts_by_doi.return_value = {
            f"10/{i}": f"Abstract {i}" for i in range(pub_count)
        }
        ai = MagicMock()
        ai.get_similar_publications = AsyncMock(return_value=[])
        ai.generate_hypothetical_document = AsyncMock(return_value="hyde-doc")
        ai.embed = AsyncMock(return_value=[1.0, 0.0])
        ai.streaming_chat.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
        pipeline = LaymanSummaryPipeline(repo, publications_repo, ai)
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=_entity(), language="en", publication_year_from=2020, publication_year_to=2024),
            state,
        )
        ai.generate_hypothetical_document.assert_not_called()
        ai.get_similar_publications.assert_not_called()
        assert state.debug["retrieval_strategy"] == "topic_mined"
        assert state.debug["hyde_used"] is False
        assert state.debug["topic_mined_selected_count"] == 2
        assert state.debug["topic_mined_fallback"] is False


# ---------------------------------------------------------------------------
# /pipeline/{type} — PIPELINE_DEBUG gates the SSE debug event
# ---------------------------------------------------------------------------

@pytest.fixture
def app():
    with patch("app.repositories.driver.startup"), patch("app.repositories.driver.shutdown"):
        from app.main import app as fastapi_app
        from app.repositories.driver import get_driver

        fastapi_app.dependency_overrides[get_driver] = lambda: MagicMock()
        yield fastapi_app
        fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _graph_first_layman_mocks():
    """Mocks for a single-pub graph-first layman summary request."""
    connections = MagicMock()
    connections.get_person_publications.return_value = [
        {"doi": "10/x", "title": "X", "year": 2022, "category": "article", "versions": None},
    ]
    connections.get_person_organizations.return_value = []
    connections.get_person_collaborators_ranked.return_value = []
    # Profile feeds a Pydantic dict field; a bare MagicMock fails validation.
    connections.get_person_profile.return_value = {}
    publications = MagicMock()
    publications.find_abstracts_by_doi.return_value = {"10/x": "Abstract for X."}
    ai = MagicMock()
    captured: dict = {}

    def streaming_chat(payload, initial_event=None, sources_event=None, entity_mentions_event=None, request_start=None):
        # Phase 1 and phase 2 both call ``streaming_chat``; only the first carries
        # the full user prompt and the optional debug envelope.
        if "first_payload" not in captured:
            captured["first_payload"] = payload
            captured["initial_event"] = initial_event
        return StreamingResponse(
            iter([f"data: {json.dumps({'token': 't'})}\n\n", "data: [DONE]\n\n"]),
            media_type="text/event-stream",
        )

    ai.streaming_chat = MagicMock(side_effect=streaming_chat)
    ai.get_similar_publications = AsyncMock(return_value=[])
    ai.generate_hypothetical_document = AsyncMock(return_value="hyde")
    return connections, publications, ai, captured


class TestPipelineDebugSSE:
    """``PIPELINE_DEBUG`` controls whether the first SSE frame includes a ``debug`` payload."""

    def test_stream_receives_initial_event_when_debug_enabled(self, app):
        from app.config import settings
        from app.repositories.connections import ConnectionsRepository
        from app.repositories.publications import PublicationsRepository
        from app.services.ai import AIService

        connections, publications, ai, captured = _graph_first_layman_mocks()
        app.dependency_overrides[ConnectionsRepository] = lambda: connections
        app.dependency_overrides[PublicationsRepository] = lambda: publications
        app.dependency_overrides[AIService] = lambda: ai
        try:
            with TestClient(app, raise_server_exceptions=False) as client, patch.object(
                settings, "PIPELINE_DEBUG", True
            ):
                resp = client.post(
                    "/pipeline/laymansummary",
                    json={"entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            for cls in (ConnectionsRepository, PublicationsRepository, AIService):
                app.dependency_overrides.pop(cls, None)

        event = captured["initial_event"]
        assert event is not None
        from app.prompts import SYSTEM_PROMPT

        assert event["system_prompt"] == SYSTEM_PROMPT
        assert "Write a quick, accessible overview" in event["user_prompt"]
        assert event["publications_found"] >= 1
        assert "temperature" in event["llm_opts"]

    def test_no_initial_event_when_debug_disabled(self, app):
        from app.config import settings
        from app.repositories.connections import ConnectionsRepository
        from app.repositories.publications import PublicationsRepository
        from app.services.ai import AIService

        connections, publications, ai, captured = _graph_first_layman_mocks()
        app.dependency_overrides[ConnectionsRepository] = lambda: connections
        app.dependency_overrides[PublicationsRepository] = lambda: publications
        app.dependency_overrides[AIService] = lambda: ai
        try:
            with TestClient(app, raise_server_exceptions=False) as client, patch.object(
                settings, "PIPELINE_DEBUG", False
            ):
                resp = client.post(
                    "/pipeline/laymansummary",
                    json={"entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            for cls in (ConnectionsRepository, PublicationsRepository, AIService):
                app.dependency_overrides.pop(cls, None)

        assert captured["initial_event"] is None

    def test_layman_instruction_appears_in_llm_user_message(self, app):
        """The built user prompt must include the layman-summary instruction text."""
        from app.prompts import PIPELINE_PROMPTS, PipelineName
        from app.repositories.connections import ConnectionsRepository
        from app.repositories.publications import PublicationsRepository
        from app.services.ai import AIService

        connections, publications, ai, captured = _graph_first_layman_mocks()
        app.dependency_overrides[ConnectionsRepository] = lambda: connections
        app.dependency_overrides[PublicationsRepository] = lambda: publications
        app.dependency_overrides[AIService] = lambda: ai
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                resp = client.post(
                    "/pipeline/laymansummary",
                    json={"entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            for cls in (ConnectionsRepository, PublicationsRepository, AIService):
                app.dependency_overrides.pop(cls, None)

        user_content = captured["first_payload"]["messages"][1]["content"]
        assert PIPELINE_PROMPTS[PipelineName.laymanSummary][:40] in user_content


# ---------------------------------------------------------------------------
# AIService.generate_hypothetical_document — HyDE output cache
# ---------------------------------------------------------------------------


class TestHydeCache:
    """The HyDE cache is keyed by (entity, language, context_titles) — all prompts for the
    same entity and language share a single slot. Tests assert the LLM is invoked exactly
    once for the hit path and twice for the miss path."""

    @pytest.mark.asyncio
    async def test_hit_on_same_default_prompt_same_entity(self):
        """Two layman-summary default-prompt calls for the same entity → HyDE LLM invoked once."""
        from app.prompts import PIPELINE_PROMPTS, PipelineName

        service = _service()
        default_prompt = PIPELINE_PROMPTS[PipelineName.laymanSummary]
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "hypothetical abstract v1"}}

        with patch.object(service, "_post", new=fake_post):
            first = await service.generate_hypothetical_document(default_prompt, "en", _entity())
            second = await service.generate_hypothetical_document(default_prompt, "en", _entity())

        assert first == "hypothetical abstract v1"
        assert second == "hypothetical abstract v1"
        assert call_count == 1  # second call served from cache

    @pytest.mark.asyncio
    async def test_hit_across_different_default_pipelines_same_language(self):
        """Layman summary and CV default prompts share the __default__:en HyDE slot."""
        from app.prompts import PIPELINE_PROMPTS, PipelineName

        service = _service()
        layman_prompt = PIPELINE_PROMPTS[PipelineName.laymanSummary]
        cv_prompt = PIPELINE_PROMPTS[PipelineName.cv]
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "hypothetical"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(layman_prompt, "en", _entity())
            await service.generate_hypothetical_document(cv_prompt, "en", _entity())

        assert call_count == 1  # both default prompts map to the same slot

    @pytest.mark.asyncio
    async def test_miss_across_languages(self):
        """EN and NL for the same entity must NOT share a cache slot."""
        from app.prompts import PIPELINE_PROMPTS, PipelineName

        service = _service()
        prompt = PIPELINE_PROMPTS[PipelineName.laymanSummary]
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(prompt, "en", _entity())
            await service.generate_hypothetical_document(prompt, "nl", _entity())

        assert call_count == 2  # different language slots

    @pytest.mark.asyncio
    async def test_hit_on_different_prompts_same_entity_and_language(self):
        """Cache is keyed by (entity, language), not prompt text — different prompts share a slot."""
        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("papers about cancer", "en", _entity())
            await service.generate_hypothetical_document("papers about climate", "en", _entity())

        assert call_count == 1  # same entity + language → cache hit

    @pytest.mark.asyncio
    async def test_hit_on_same_prompt_repeat(self):
        """Same prompt repeated → second call hits cache."""
        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("papers about cancer", "en", _entity())
            await service.generate_hypothetical_document("papers about cancer", "en", _entity())

        assert call_count == 1

    @pytest.mark.asyncio
    async def test_miss_across_entities(self):
        """Same prompt on different entities must not share a slot."""
        from app.prompts import PIPELINE_PROMPTS, PipelineName

        service = _service()
        prompt = PIPELINE_PROMPTS[PipelineName.laymanSummary]
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        alice = EntityRef(id="alice", type="person", label="Alice")
        bob = EntityRef(id="bob", type="person", label="Bob")
        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(prompt, "en", alice)
            await service.generate_hypothetical_document(prompt, "en", bob)

        assert call_count == 2

    @pytest.mark.asyncio
    async def test_cache_disabled_when_ttl_zero(self):
        """HYDE_CACHE_TTL_SECONDS=0 disables the cache entirely."""
        from app.services.ai import settings as ai_settings

        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(ai_settings, "HYDE_CACHE_TTL_SECONDS", 0), \
             patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("p", "en", _entity())
            await service.generate_hypothetical_document("p", "en", _entity())

        assert call_count == 2

    @pytest.mark.asyncio
    async def test_failed_generation_is_not_cached(self):
        """A prompt-fallback (empty content or upstream error) must NOT poison the cache."""
        from app.exceptions import AIServiceConnectionError

        service = _service()
        calls: list[str] = []

        async def fake_post(url, payload):
            calls.append("post")
            if len(calls) == 1:
                raise AIServiceConnectionError("boom")
            return {"message": {"content": "recovered abstract"}}

        with patch.object(service, "_post", new=fake_post):
            first = await service.generate_hypothetical_document("p", "en", _entity())
            second = await service.generate_hypothetical_document("p", "en", _entity())

        assert first == "p"  # fell back to prompt
        assert second == "recovered abstract"  # second call NOT served from cache
        assert len(calls) == 2
