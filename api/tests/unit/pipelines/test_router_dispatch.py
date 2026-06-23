# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Router-level tests: every ``PipelineName`` is served from the registry resolver."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.prompts import PipelineName


@pytest.fixture
def app():
    """FastAPI app with Neo4j driver patched out."""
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


ENTITY_PAYLOAD = {"id": "test-id", "type": "person", "label": "Test Person"}


def _sse_ok():
    """Minimal successful SSE body ending with ``[DONE]``."""
    chunks = [f"data: {json.dumps({'token': 'x'})}\n\n", "data: [DONE]\n\n"]
    return StreamingResponse(iter(chunks), media_type="text/event-stream")


class TestPipelineRouterDispatch:
    """The router resolves pipelines via ``_pipeline_registry`` (``build_registry`` when tests override DI)."""

    def test_registry_receives_request_for_each_enum_member(self, client, app):
        """Stub every registry entry and assert the matching pipeline's ``run`` is invoked."""
        fake_pipeline = MagicMock()
        fake_pipeline.run = AsyncMock(return_value=_sse_ok())

        def fake_registry(_connections, _publications, _ai):
            return {name: fake_pipeline for name in PipelineName}

        with patch("app.routers.pipeline.build_registry", side_effect=fake_registry):
            for name in PipelineName:
                if name == PipelineName.topicExperts:
                    body = {
                        "entity": {"id": "org-1", "type": "organization", "label": "Test Org"},
                        "topic": "machine learning",
                    }
                elif name == PipelineName.cv:
                    body = {"entity": ENTITY_PAYLOAD}
                else:
                    body = {"entity": ENTITY_PAYLOAD}
                resp = client.post(f"/pipeline/{name.value}", json=body)
                assert resp.status_code == 200, name
        assert fake_pipeline.run.await_count == len(list(PipelineName))

    def test_missing_registry_entry_returns_503(self, client, app):
        """A ``KeyError`` from ``build_registry`` maps to HTTP 503."""
        with patch("app.routers.pipeline.build_registry", return_value={}):
            resp = client.post("/pipeline/laymansummary", json={"entity": ENTITY_PAYLOAD})
        assert resp.status_code == 503
