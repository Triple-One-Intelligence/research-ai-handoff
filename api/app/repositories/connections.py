# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.exceptions import ConnectionsError
from app.repositories.driver import DriverDep
from app.repositories.queries import (
    ORG_EXTERNAL_COLLABORATORS_RANKED,
    ORG_RELATED_ORGS_RANKED,
    PERSON_COLLAB_ORGANIZATIONS,
    PERSON_COLLABORATORS_RANKED,
    org_members_query,
    org_publications_query,
    org_related_orgs_query,
    person_collaborators_query,
    person_organizations_query,
    person_publications_query,
)
from app.schemas.connections import NameSort, PublicationsSort


class ConnectionsRepository:
    """Neo4j data access for entity connection and ranking queries."""

    def __init__(self, driver: DriverDep):
        self._driver = driver

    # _run is the single execution point for all Cypher queries in this repository.
    # A new session is opened per call so concurrent pipeline queries (run via
    # asyncio.to_thread) each get their own connection; Neo4j sessions are not thread-safe.
    # Any Neo4j exception is caught here and re-raised as ConnectionsError so the
    # service layer never needs to handle raw driver exceptions.
    def _run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        """Execute a Cypher query and convert driver errors to domain errors.

        Raises:
            ConnectionsError: If query execution fails for any database reason.
        """
        try:
            with self._driver.session() as session:
                return session.run(query, **params).data()
        except Exception as exc:
            raise ConnectionsError("Database query failed") from exc

    # Keyword-only arguments (*) are enforced so callers cannot accidentally pass cursor
    # values positionally and silently bind them to the wrong parameter.

    def get_person_collaborators(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_author_id: str | None,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict]:
        """Fetch collaborator rows for a person with cursor and sort parameters."""
        return self._run(
            person_collaborators_query(sort),
            # Cypher parameters use camelCase to match the convention in the query strings.
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
        )

    def get_person_publications(
        self,
        entity_id: str,
        *,
        sort: PublicationsSort,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
        dedup_year_fallback: int,
        year_fallback: int,
        year_from: int | None,
        year_to: int | None,
        cursor_has_year: str | None,
        cursor_year: str | None,
        cursor_key: str | None,
        cursor_doi: str | None,
    ) -> list[dict]:
        """Fetch person publications using sort/year/cursor constraints."""
        return self._run(
            person_publications_query(sort),
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            dedupYearFallback=dedup_year_fallback,
            yearFallback=year_fallback,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            cursorHasYear=cursor_has_year,
            cursorYear=cursor_year,
            cursorKey=cursor_key,
            cursorDoi=cursor_doi,
        )

    def get_org_publications(
        self,
        entity_id: str,
        *,
        sort: PublicationsSort,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
        dedup_year_fallback: int,
        year_fallback: int,
        year_from: int | None,
        year_to: int | None,
        cursor_has_year: str | None,
        cursor_year: str | None,
        cursor_key: str | None,
        cursor_doi: str | None,
    ) -> list[dict]:
        """Fetch organization publications using sort/year/cursor constraints."""
        # entityId rather than rootValue because org publications are fetched via the
        # organisation node directly, not via a person-root traversal.
        return self._run(
            org_publications_query(sort),
            entityId=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            dedupYearFallback=dedup_year_fallback,
            yearFallback=year_fallback,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            cursorHasYear=cursor_has_year,
            cursorYear=cursor_year,
            cursorKey=cursor_key,
            cursorDoi=cursor_doi,
        )

    def get_person_organizations(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
    ) -> list[dict]:
        """Fetch a person's affiliated organizations with keyset pagination inputs."""
        return self._run(
            person_organizations_query(sort),
            rootValue=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
        )

    def get_org_related_orgs(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
    ) -> list[dict]:
        """Fetch related organizations for an organization with keyset pagination inputs."""
        return self._run(
            org_related_orgs_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
        )

    def get_org_members(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_author_id: str | None,
    ) -> list[dict]:
        """Fetch organization members with name/id cursor parameters."""
        return self._run(
            org_members_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
        )

    # "Ranked" methods return items ordered by a relevance score (shared publications or
    # shared members) rather than alphabetically. They are used by the pipeline service
    # to build LLM context, not by the paginated API endpoints.

    def get_person_collaborators_ranked(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch top collaborators ranked for pipeline enrichment context."""
        return self._run(
            PERSON_COLLABORATORS_RANKED,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )

    def get_person_collab_organizations(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch organizations ranked by overlap with a person's collaborators."""
        return self._run(
            PERSON_COLLAB_ORGANIZATIONS,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )

    def get_org_related_orgs_ranked(self, entity_id: str, *, limit: int) -> list[dict]:
        """Fetch organizations ranked by shared-member relevance."""
        return self._run(ORG_RELATED_ORGS_RANKED, entityId=entity_id, limit=limit)

    # External collaborators: people who have co-authored with org members but are not
    # themselves members of the organisation. Ranked by number of shared publications.
    def get_org_external_collaborators_ranked(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch non-member collaborators ranked by shared publications."""
        return self._run(
            ORG_EXTERNAL_COLLABORATORS_RANKED,
            entityId=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )
