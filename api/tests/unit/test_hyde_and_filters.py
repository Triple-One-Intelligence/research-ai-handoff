# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for HyDE generation, year-filter threading through the RAG pipeline,
and PIPELINE_DEBUG SSE event emission on the new DI-based architecture."""

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.schemas.ai import EntityRef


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
            out = await service.generate_hypothetical_document("What is their work?", _entity())
        assert "graph neural networks" in out

    @pytest.mark.asyncio
    async def test_falls_back_to_raw_prompt_on_empty_content(self):
        service = _service()
        with patch.object(service, "_post", new=AsyncMock(return_value={"message": {"content": ""}})):
            out = await service.generate_hypothetical_document("fallback prompt", _entity())
        assert out == "fallback prompt"

    @pytest.mark.asyncio
    async def test_falls_back_to_raw_prompt_on_upstream_error(self):
        from app.exceptions import AIServiceConnectionError

        service = _service()
        with patch.object(service, "_post", new=AsyncMock(side_effect=AIServiceConnectionError("boom"))):
            out = await service.generate_hypothetical_document("original", _entity())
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
                "q", _entity(), context_titles=["Deep learning for X", "Transformer survey"],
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
            await service.generate_hypothetical_document("q", _entity(), context_titles=titles)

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
            await service.generate_hypothetical_document("q", _entity(), context_titles=[])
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
            await service.generate_hypothetical_document("q", _entity())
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
                "q", _entity(), top_k=10, year_from=2020, year_to=2024,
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
            out = await service.get_similar_publications("q", _entity(), top_k=10, year_from=2020)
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
                "q", _entity(), top_k=10, year_from=2020, year_to=2024,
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
                "q", _entity(), top_k=10, use_hyde=True, hyde_text="pre-computed HyDE doc",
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
            out = await service.get_similar_publications("q", _entity(), top_k=10)
        assert [p["doi"] for p in out] == ["10/a"]

    @pytest.mark.asyncio
    async def test_overfetches_when_year_filter_active(self):
        publications = MagicMock()
        publications.find_similar_by_vector.return_value = []
        service = _service(publications=publications)
        with patch.object(service, "embed", new=AsyncMock(return_value=[0.0])):
            await service.get_similar_publications(
                "q", _entity(), top_k=10, year_from=2020,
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
            await service.get_similar_publications("raw prompt", _entity(), top_k=10)
        embed.assert_awaited_once_with("raw prompt")
        assert not hyde.called


# ---------------------------------------------------------------------------
# PipelineRequest schema
# ---------------------------------------------------------------------------

class TestPipelineRequestSchema:
    def test_accepts_year_filters_and_prompt(self):
        from app.schemas.ai import PipelineRequest

        req = PipelineRequest(
            prompt="go",
            entity=_entity(),
            publication_year_from=2020,
            publication_year_to=2024,
        )
        assert req.prompt == "go"
        assert req.publication_year_from == 2020
        assert req.publication_year_to == 2024

    def test_prompt_and_year_filters_optional(self):
        from app.schemas.ai import PipelineRequest

        req = PipelineRequest(entity=_entity())
        assert req.prompt is None
        assert req.publication_year_from is None
        assert req.publication_year_to is None


# ---------------------------------------------------------------------------
# Debug sink (ContextVar-scoped, populated by context builders, emitted by router)
# ---------------------------------------------------------------------------

class TestDebugSink:
    def test_dbg_noop_without_sink(self):
        from app.services import pipeline as svc

        svc._dbg("anything", {"x": 1})  # silent no-op — must not raise

    def test_dbg_populates_when_sink_set(self):
        from app.services import pipeline as svc

        sink: dict = {}
        tok = svc.set_debug_sink(sink)
        try:
            svc._dbg("pipeline", "executive_summary")
            svc._dbg("hyde_used", True)
        finally:
            svc.reset_debug_sink(tok)
        assert sink == {"pipeline": "executive_summary", "hyde_used": True}

    def test_dbg_scoped_by_contextvar(self):
        from app.services import pipeline as svc

        sink: dict = {}
        tok = svc.set_debug_sink(sink)
        svc._dbg("a", 1)
        svc.reset_debug_sink(tok)
        svc._dbg("b", 2)  # after reset → no-op
        assert sink == {"a": 1}


# ---------------------------------------------------------------------------
# PipelineService.executive_summary_context — year filter + debug sink population
# ---------------------------------------------------------------------------

class _FakePub:
    """Stand-in for app.schemas.entities.Publication for the publications list."""
    def __init__(self, doi, title="t", year=2022, category="article", versions=None):
        self.doi = doi
        self.title = title
        self.year = year
        self.category = category
        self.versions = versions or []


def _pipeline_with(
    *,
    publications_rows,
    similar_docs=None,
    graph_sections=None,
):
    """Build a PipelineService wired for executive_summary_context tests.

    publications_rows feeds the repo's get_person_publications path. similar_docs is the
    fake AI.get_similar_publications result. graph_sections stubs _person_graph_sections.
    """
    from app.services.pipeline import PipelineService

    repo = MagicMock()
    repo.get_person_publications.return_value = publications_rows
    repo.get_org_publications.return_value = publications_rows
    repo.get_person_organizations.return_value = []
    repo.get_person_collaborators_ranked.return_value = []

    publications_repo = MagicMock()
    publications_repo.find_abstracts_by_doi.return_value = {}

    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=similar_docs or [])
    ai.generate_hypothetical_document = AsyncMock(return_value="hyde-doc")
    ai.streaming_chat.return_value = StreamingResponse(iter([]), media_type="text/event-stream")

    svc = PipelineService(repo=repo, publications=publications_repo, ai=ai)
    if graph_sections is not None:
        async def fake_sections(_entity_id, _language="en"):
            return graph_sections
        svc._person_graph_sections = fake_sections  # type: ignore[method-assign]
        svc._org_graph_sections = fake_sections  # type: ignore[method-assign]
    return svc, ai


class TestExecutiveSummaryContext:
    @pytest.mark.asyncio
    async def test_graph_first_path_populates_debug(self):
        """With ≤ threshold pubs: retrieval_strategy=graph_first, no HyDE, no vector search."""
        from app.services import pipeline as svc_mod
        from app.utils.formatters import format_publications

        # 3 rows matching the shape format_publications expects — keep it minimal.
        rows = [
            {"doi": f"10/{i}", "title": f"T{i}", "year": 2022, "category": "article"}
            for i in range(3)
        ]
        # Validate our shape is acceptable to format_publications.
        assert format_publications(rows)

        svc, ai = _pipeline_with(publications_rows=rows, graph_sections=["section"])
        sink: dict = {}
        tok = svc_mod.set_debug_sink(sink)
        try:
            await svc.executive_summary_context(_entity(), "q", year_from=2020, year_to=2024)
        finally:
            svc_mod.reset_debug_sink(tok)

        assert sink["retrieval_strategy"] == "graph_first"
        assert sink["hyde_used"] is False
        assert sink["year_filter"] == {"from": 2020, "to": 2024}
        assert sink["graph_pub_count"] == 3
        assert {p["doi"] for p in sink["publications"]} == {"10/0", "10/1", "10/2"}
        ai.get_similar_publications.assert_not_called()
        ai.generate_hypothetical_document.assert_not_called()

    @pytest.mark.asyncio
    async def test_vector_hyde_path_passes_titles_and_year_filter(self):
        """With > threshold pubs: HyDE runs with top-5 titles; vector search receives year filter."""
        from app.services import pipeline as svc_mod

        # 11 rows triggers the vector-search branch (threshold = 10).
        rows = [
            {"doi": f"10/{i}", "title": f"Title {i}", "year": 2022, "category": "article"}
            for i in range(11)
        ]
        similar_docs = [
            {"doi": "10/a", "title": "A", "year": 2022, "category": "article", "abstract": "x"},
        ]

        svc, ai = _pipeline_with(
            publications_rows=rows, similar_docs=similar_docs, graph_sections=["section"],
        )
        sink: dict = {}
        tok = svc_mod.set_debug_sink(sink)
        try:
            await svc.executive_summary_context(_entity(), "q", year_from=2020, year_to=2024)
        finally:
            svc_mod.reset_debug_sink(tok)

        # HyDE was called with the top-5 titles from the graph pool.
        hyde_call = ai.generate_hypothetical_document.call_args
        assert hyde_call.kwargs.get("context_titles") == [f"Title {i}" for i in range(5)]
        # Vector search received the year filter and the pre-computed HyDE text.
        sim_call = ai.get_similar_publications.call_args
        assert sim_call.kwargs["year_from"] == 2020
        assert sim_call.kwargs["year_to"] == 2024
        assert sim_call.kwargs["hyde_text"] == "hyde-doc"
        # Debug sink reflects the path.
        assert sink["retrieval_strategy"] == "vector_hyde"
        assert sink["hyde_used"] is True
        assert sink["hyde_text"] == "hyde-doc"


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


def _pipeline_mock(populate_sink=False):
    """Mock PipelineService that optionally writes to the debug sink during context build."""
    from app.services import pipeline as svc_mod

    async def fake_exec_summary(entity, prompt, language="en", year_from=None, year_to=None):
        if populate_sink:
            svc_mod._dbg("pipeline", "executive_summary")
            svc_mod._dbg("publications", [{"doi": "10/x", "title": "X", "year": 2022}])
            svc_mod._dbg("retrieval_strategy", "vector_hyde")
            svc_mod._dbg("hyde_used", True)
            svc_mod._dbg("hyde_text", "hypothetical abstract text")
        return "SYSTEM-PROMPT"

    mock = MagicMock()
    mock.executive_summary_context = fake_exec_summary
    mock.cv_context = AsyncMock(return_value="SYSTEM-PROMPT")
    mock.top_organizations_context = AsyncMock(return_value="SYSTEM-PROMPT")
    mock.top_collaborators_context = AsyncMock(return_value="SYSTEM-PROMPT")
    mock.recent_publications_context = AsyncMock(return_value="SYSTEM-PROMPT")
    mock.stream.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
    mock.stream_two_phase.return_value = StreamingResponse(iter([]), media_type="text/event-stream")
    return mock


@contextmanager
def _override(app, mock):
    from app.services.pipeline import PipelineService

    app.dependency_overrides[PipelineService] = lambda: mock
    try:
        yield
    finally:
        app.dependency_overrides.pop(PipelineService, None)


class TestPipelineDebugSSE:
    def test_stream_receives_initial_event_when_debug_enabled(self, app):
        from app.routers import pipeline as router_module
        from app.services.pipeline import PipelineService

        mock = _pipeline_mock(populate_sink=True)
        captured: dict = {}

        def capture_stream(system_prompt, user_prompt, language="en", extra_options=None, initial_event=None):
            captured["initial_event"] = initial_event
            captured["extra_options"] = extra_options
            return StreamingResponse(iter([]), media_type="text/event-stream")

        mock.stream_two_phase.side_effect = capture_stream

        app.dependency_overrides[PipelineService] = lambda: mock
        try:
            with TestClient(app, raise_server_exceptions=False) as client, \
                 patch.object(router_module.settings, "PIPELINE_DEBUG", True):
                resp = client.post(
                    "/pipeline/executiveSummary",
                    json={"prompt": "go", "entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            app.dependency_overrides.pop(PipelineService, None)

        event = captured["initial_event"]
        assert event is not None
        assert event["system_prompt"] == "SYSTEM-PROMPT"
        assert event["user_prompt"] == "go"
        assert event["publications_found"] == 1
        assert event["hyde_text"] == "hypothetical abstract text"
        # Sampling options are attached so the frontend debug panel can display them.
        assert "temperature" in captured["extra_options"]

    def test_no_initial_event_when_debug_disabled(self, app):
        from app.routers import pipeline as router_module
        from app.services.pipeline import PipelineService

        mock = _pipeline_mock(populate_sink=True)
        captured: dict = {}

        def capture_stream(system_prompt, user_prompt, language="en", extra_options=None, initial_event=None):
            captured["initial_event"] = initial_event
            return StreamingResponse(iter([]), media_type="text/event-stream")

        mock.stream_two_phase.side_effect = capture_stream

        app.dependency_overrides[PipelineService] = lambda: mock
        try:
            with TestClient(app, raise_server_exceptions=False) as client, \
                 patch.object(router_module.settings, "PIPELINE_DEBUG", False):
                resp = client.post(
                    "/pipeline/executiveSummary",
                    json={"prompt": "go", "entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            app.dependency_overrides.pop(PipelineService, None)

        assert captured["initial_event"] is None

    def test_prompt_falls_back_to_default_when_missing(self, app):
        """A request without a `prompt` field still works — the router falls back to the
        per-pipeline default prompt defined in app.prompts."""
        from app.services.pipeline import PipelineService

        mock = _pipeline_mock()
        captured: dict = {}

        def capture_stream(system_prompt, user_prompt, language="en", extra_options=None, initial_event=None):
            captured["user_prompt"] = user_prompt
            return StreamingResponse(iter([]), media_type="text/event-stream")

        mock.stream_two_phase.side_effect = capture_stream

        app.dependency_overrides[PipelineService] = lambda: mock
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                resp = client.post(
                    "/pipeline/executiveSummary",
                    json={"entity": {"id": "e1", "type": "person", "label": "A"}},
                )
                assert resp.status_code == 200
        finally:
            app.dependency_overrides.pop(PipelineService, None)

        from app.prompts import get_pipeline_prompt
        assert captured["user_prompt"] == get_pipeline_prompt("executiveSummary", "en")


# ---------------------------------------------------------------------------
# AIService.generate_hypothetical_document — HyDE output cache
# ---------------------------------------------------------------------------


class TestHydeCache:
    """The HyDE cache is keyed two ways: default pipeline prompts collapse to an
    entity+language slot; custom prompts include their raw text. Tests assert the LLM is
    invoked exactly once for the hit path and twice for the miss path."""

    @pytest.mark.asyncio
    async def test_hit_on_same_default_prompt_same_entity(self):
        """Two exec-summary calls for the same entity → HyDE LLM invoked once."""
        from app.prompts import get_pipeline_prompt

        service = _service()
        default_prompt = get_pipeline_prompt("executiveSummary", "en")
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "hypothetical abstract v1"}}

        with patch.object(service, "_post", new=fake_post):
            first = await service.generate_hypothetical_document(default_prompt, _entity())
            second = await service.generate_hypothetical_document(default_prompt, _entity())

        assert first == "hypothetical abstract v1"
        assert second == "hypothetical abstract v1"
        assert call_count == 1  # second call served from cache

    @pytest.mark.asyncio
    async def test_hit_across_different_default_pipelines_same_language(self):
        """Exec-summary and CV both use default prompts → share the __default__:en slot."""
        from app.prompts import get_pipeline_prompt

        service = _service()
        exec_prompt = get_pipeline_prompt("executiveSummary", "en")
        cv_prompt = get_pipeline_prompt("cv", "en")
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "hypothetical"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(exec_prompt, _entity())
            await service.generate_hypothetical_document(cv_prompt, _entity())

        assert call_count == 1  # both default prompts map to the same slot

    @pytest.mark.asyncio
    async def test_miss_across_languages(self):
        """EN and NL versions of the same default prompt must NOT share a slot."""
        from app.prompts import get_pipeline_prompt

        service = _service()
        en_prompt = get_pipeline_prompt("executiveSummary", "en")
        nl_prompt = get_pipeline_prompt("executiveSummary", "nl")
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(en_prompt, _entity())
            await service.generate_hypothetical_document(nl_prompt, _entity())

        assert call_count == 2  # different language slots

    @pytest.mark.asyncio
    async def test_miss_on_custom_prompt_even_for_same_entity(self):
        """Custom prompts are keyed by their raw text → different prompts → different slots."""
        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("papers about cancer", _entity())
            await service.generate_hypothetical_document("papers about climate", _entity())

        assert call_count == 2

    @pytest.mark.asyncio
    async def test_hit_on_same_custom_prompt_repeat(self):
        """Same custom prompt repeated → second call hits."""
        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document("papers about cancer", _entity())
            await service.generate_hypothetical_document("papers about cancer", _entity())

        assert call_count == 1

    @pytest.mark.asyncio
    async def test_miss_across_entities(self):
        """Same prompt on different entities must not share a slot."""
        from app.prompts import get_pipeline_prompt

        service = _service()
        prompt = get_pipeline_prompt("executiveSummary", "en")
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"message": {"content": "doc"}}

        alice = EntityRef(id="alice", type="person", label="Alice")
        bob = EntityRef(id="bob", type="person", label="Bob")
        with patch.object(service, "_post", new=fake_post):
            await service.generate_hypothetical_document(prompt, alice)
            await service.generate_hypothetical_document(prompt, bob)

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
            await service.generate_hypothetical_document("p", _entity())
            await service.generate_hypothetical_document("p", _entity())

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
            first = await service.generate_hypothetical_document("p", _entity())
            second = await service.generate_hypothetical_document("p", _entity())

        assert first == "p"  # fell back to prompt
        assert second == "recovered abstract"  # second call NOT served from cache
        assert len(calls) == 2
