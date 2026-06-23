# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import os
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.config import settings
from app.exceptions import AIServiceConnectionError, AIServiceResponseError
from app.services.ai import AIService, clear_embed_cache


def _service(http_client=None):
    return AIService(publications=MagicMock(), http_client=http_client or MagicMock())


class TestConfigDefaults:
    def test_ai_service_url_from_env(self):
        assert settings.AI_SERVICE_URL == os.environ["AI_SERVICE_URL"]

    def test_chat_model_default(self):
        assert settings.CHAT_MODEL == os.getenv("CHAT_MODEL", "gemma4:26b")

    def test_embed_model_default(self):
        assert settings.EMBED_MODEL == os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b")

    def test_embed_dimensions_default(self):
        assert settings.EMBED_DIMENSIONS == int(os.getenv("EMBED_DIMENSIONS", "1024"))

    def test_chat_max_tokens_default(self):
        assert settings.CHAT_MAX_TOKENS == int(os.getenv("CHAT_MAX_TOKENS", "2048"))

    def test_embed_num_gpu_default(self):
        assert settings.EMBED_NUM_GPU == int(os.getenv("EMBED_NUM_GPU", "1"))

    def test_rag_timing_flag_is_boolean(self):
        # RAG_TIMING toggles structured rag_timing log lines for profiling.
        assert isinstance(settings.RAG_TIMING, bool)


class TestPost:
    @pytest.mark.asyncio
    async def test_successful_request(self):
        mock_response = AsyncMock()
        mock_response.json = lambda: {"result": "ok"}
        mock_response.raise_for_status = lambda: None

        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        service = _service(http_client=mock_client)
        result = await service._post("http://fake/api", {"key": "val"})

        assert result == {"result": "ok"}
        mock_client.post.assert_called_once_with("http://fake/api", json={"key": "val"}, timeout=60.0)

    @pytest.mark.asyncio
    async def test_request_error_raises(self):
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.RequestError("connection failed", request=None)

        service = _service(http_client=mock_client)
        with pytest.raises(AIServiceConnectionError, match="connection failed"):
            await service._post("http://fake/api", {})

    @pytest.mark.asyncio
    async def test_http_status_error_raises(self):
        mock_response = AsyncMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("server error", request=None, response=mock_response)
        )

        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        service = _service(http_client=mock_client)
        with pytest.raises(AIServiceResponseError):
            await service._post("http://fake/api", {})


class TestEmbed:
    @pytest.mark.asyncio
    async def test_returns_embedding_vector(self):
        fake_vector = [0.1, 0.2, 0.3]
        service = _service()

        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": [fake_vector]},
        ):
            result = await service.embed("hello world")

        assert result == fake_vector

    @pytest.mark.asyncio
    async def test_builds_correct_request(self):
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.1]]})

        with patch.object(service, "_post", mock_post):
            await service.embed("test input")

        mock_post.assert_called_once_with(
            f"{settings.AI_SERVICE_URL}/api/embed",
            {
                "input": "test input",
                "model": settings.EMBED_MODEL,
                "options": {"num_gpu": settings.EMBED_NUM_GPU},
                "keep_alive": -1,
            },
        )

    @pytest.mark.asyncio
    async def test_empty_embeddings_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": []},
        ):
            with pytest.raises(AIServiceResponseError, match="empty embeddings"):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_none_embeddings_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": None},
        ):
            with pytest.raises(AIServiceResponseError):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_empty_inner_list_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": [[]]},
        ):
            with pytest.raises(AIServiceResponseError):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_embed_cache_reuses_first_response(self):
        # Identical prompt hits cache; Ollama is called once.
        await clear_embed_cache()
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.1, 0.2]]})
        with patch.object(service, "_post", mock_post):
            first = await service.embed("same prompt")
            second = await service.embed("same prompt")
        assert first == second == [0.1, 0.2]
        assert mock_post.call_count == 1

    @pytest.mark.asyncio
    async def test_embed_cache_disabled_when_ttl_zero(self):
        # TTL 0 skips cache so every call hits the AI service.
        await clear_embed_cache()
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.9]]})
        with patch.object(settings, "EMBED_CACHE_TTL_SECONDS", 0):
            with patch.object(service, "_post", mock_post):
                await service.embed("dup")
                await service.embed("dup")
        assert mock_post.call_count == 2
