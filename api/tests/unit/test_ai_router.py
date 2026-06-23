# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.exceptions import AIServiceConnectionError
from app.repositories.publications import VECTOR_SEARCH_MULTIPLIER
from app.schemas.ai import EntityRef
from app.services.ai import AIService


def _service():
    return AIService(publications=MagicMock(), http_client=MagicMock())


class TestEntityRefContextText:
    def test_context_text_person(self):
        result = EntityRef(id="p1", type="person", label="John").context_text()
        assert "person" in result
        assert "John" in result

    def test_context_text_organization(self):
        result = EntityRef(id="o1", type="organization", label="UU").context_text()
        assert "organization" in result
        assert "UU" in result

    def test_vector_search_multiplier_constant(self):
        assert isinstance(VECTOR_SEARCH_MULTIPLIER, int)
        assert VECTOR_SEARCH_MULTIPLIER > 1


class TestGetSimilarPublications:
    @pytest.mark.asyncio
    async def test_ai_service_down(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        with patch.object(service, "embed", new_callable=AsyncMock) as mock_embed:
            mock_embed.side_effect = AIServiceConnectionError("AI service down")
            with pytest.raises(AIServiceConnectionError):
                await service.get_similar_publications("test prompt", "en", entity, top_k=5)

    @pytest.mark.asyncio
    async def test_empty_results(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 768):
            result = await service.get_similar_publications("test", "en", entity, top_k=5)
            assert result == []

    @pytest.mark.asyncio
    async def test_person_scoped(self):
        service = _service()
        entity = EntityRef(id="person-123", type="person", label="Test Person")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 768):
            await service.get_similar_publications("test", "en", entity, top_k=5)
            call_args = service.publications.find_similar_by_vector.call_args
            assert call_args.args[1] == entity or call_args.kwargs.get("entity") == entity
