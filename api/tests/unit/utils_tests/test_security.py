# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.config import settings
from app.utils.security import (
    BodySizeLimitMiddleware,
    PipelineSlots,
    RateLimitMiddleware,
)


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)

    @app.get("/thing")
    def thing():
        return {"ok": True}

    @app.post("/pipeline/x")
    def pipe():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


class TestRateLimit:
    def test_general_budget_enforced_per_client(self):
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 3):
            for _ in range(3):
                assert client.get("/thing").status_code == 200
            resp = client.get("/thing")
        assert resp.status_code == 429
        assert resp.headers["Retry-After"]

    def test_pipeline_budget_is_separate_and_tighter(self):
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_PIPELINE_PER_MINUTE", 1), \
             patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 100):
            assert client.post("/pipeline/x").status_code == 200
            assert client.post("/pipeline/x").status_code == 429
            # Cheap routes keep working when the pipeline bucket is exhausted.
            assert client.get("/thing").status_code == 200

    def test_clients_have_independent_budgets(self):
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 1):
            assert client.get("/thing", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
            assert client.get("/thing", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
            assert client.get("/thing", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200

    def test_spoofed_prefix_cannot_claim_fresh_budget(self):
        # The rightmost public IP is the real client (appended by our proxy);
        # attacker-injected fakes sit left of it and must be ignored.
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 1):
            real = "8.8.8.8"  # must be is_global, like real internet clients
            assert client.get("/thing", headers={"X-Forwarded-For": f"1.1.1.1, {real}"}).status_code == 200
            resp = client.get("/thing", headers={"X-Forwarded-For": f"2.2.2.2, {real}"})
            assert resp.status_code == 429

    def test_health_is_never_throttled(self):
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 1):
            for _ in range(5):
                assert client.get("/health").status_code == 200

    def test_zero_disables(self):
        client = TestClient(_app())
        with patch.object(settings, "RATE_LIMIT_GENERAL_PER_MINUTE", 0):
            for _ in range(10):
                assert client.get("/thing").status_code == 200


class TestBodySizeLimit:
    def test_oversized_body_rejected(self):
        client = TestClient(_app())
        with patch.object(settings, "MAX_REQUEST_BODY_BYTES", 10):
            resp = client.post("/pipeline/x", content=b"x" * 11,
                               headers={"Content-Length": "11"})
        assert resp.status_code == 413


class TestPipelineSlots:
    def test_acquire_release_cycle(self):
        slots = PipelineSlots()
        with patch.object(settings, "PIPELINE_MAX_CONCURRENT", 2):
            slots.acquire()
            slots.acquire()
            with pytest.raises(HTTPException) as exc:
                slots.acquire()
            assert exc.value.status_code == 429
            slots.release()
            slots.acquire()  # freed slot is reusable

    def test_zero_means_unlimited(self):
        slots = PipelineSlots()
        with patch.object(settings, "PIPELINE_MAX_CONCURRENT", 0):
            for _ in range(20):
                slots.acquire()
