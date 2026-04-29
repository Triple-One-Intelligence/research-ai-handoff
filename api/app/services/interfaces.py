# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from abc import ABC, abstractmethod

from fastapi.responses import StreamingResponse

from app.schemas.ai import EntityRef, LLMPayload
from app.schemas.connections import (
    DEFAULT_ORGANIZATIONS_SORT,
    DEFAULT_PEOPLE_SORT,
    DEFAULT_PUBLICATIONS_SORT,
    ConnectionsPayload,
    NameSort,
    PublicationsResult,
    PublicationsSort,
)
from app.schemas.entities import Member, Organization, Person, Suggestions


class AbstractConnectionsService(ABC):
    @abstractmethod
    def get_connections(
        self,
        entity_id: str,
        entity_type: str,
        max_publications: int = 50,
        max_collaborators: int = 50,
        max_organizations: int = 50,
        max_members: int = 50,
        collaborators_sort: NameSort = DEFAULT_PEOPLE_SORT,
        publications_sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
        organizations_sort: NameSort = DEFAULT_ORGANIZATIONS_SORT,
        members_sort: NameSort = DEFAULT_PEOPLE_SORT,
        publication_year_from: int | None = None,
        publication_year_to: int | None = None,
    ) -> ConnectionsPayload: ...

    @abstractmethod
    def get_collaborators(
        self,
        entity_id: str,
        entity_type: str,
        max_collaborators: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_PEOPLE_SORT,
    ) -> list[Person]: ...

    @abstractmethod
    def get_publications(
        self,
        entity_id: str,
        entity_type: str,
        fetch_limit: int,
        cursor: str | None = None,
        sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
        publication_year_from: int | None = None,
        publication_year_to: int | None = None,
    ) -> PublicationsResult: ...

    @abstractmethod
    def get_organizations(
        self,
        entity_id: str,
        entity_type: str,
        max_organizations: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_ORGANIZATIONS_SORT,
    ) -> list[Organization]: ...

    @abstractmethod
    def get_members(
        self,
        entity_id: str,
        entity_type: str,
        max_members: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_PEOPLE_SORT,
    ) -> list[Member]: ...


class AbstractAutocompleteService(ABC):
    @abstractmethod
    def get_suggestions(self, query: str, limit: int) -> Suggestions: ...


class AbstractAIService(ABC):
    @abstractmethod
    async def embed(self, text: str) -> list[float]: ...

    @abstractmethod
    async def get_similar_publications(
        self,
        prompt: str,
        entity: EntityRef,
        top_k: int,
        *,
        use_hyde: bool = False,
        hyde_text: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[dict]: ...

    @abstractmethod
    async def generate_hypothetical_document(
        self,
        prompt: str,
        entity: EntityRef,
        context_titles: list[str] | None = None,
    ) -> str: ...

    @abstractmethod
    def streaming_chat(self, payload: LLMPayload, initial_event: dict | None = None) -> StreamingResponse: ...


class AbstractPipelineService(ABC):
    @abstractmethod
    async def executive_summary_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str: ...

    @abstractmethod
    async def cv_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str: ...

    @abstractmethod
    async def layman_summary_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str: ...

    @abstractmethod
    async def top_organizations_context(self, entity: EntityRef, prompt: str, language: str = "en") -> str: ...

    @abstractmethod
    async def top_collaborators_context(self, entity: EntityRef, prompt: str, language: str = "en") -> str: ...

    @abstractmethod
    async def recent_publications_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str: ...

    @abstractmethod
    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        extra_options: dict | None = None,
        initial_event: dict | None = None,
    ) -> StreamingResponse: ...

    @abstractmethod
    def stream_two_phase(
        self,
        system_prompt: str,
        user_prompt: str,
        language: str = "en",
        extra_options: dict | None = None,
        initial_event: dict | None = None,
    ) -> StreamingResponse: ...
