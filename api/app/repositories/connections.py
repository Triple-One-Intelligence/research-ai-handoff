# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.config import settings
from app.exceptions import ConnectionsError
from app.repositories.driver import DriverDep
from app.repositories.cypher import load as load_cypher
from app.repositories.queries import (
    ORG_EXTERNAL_COLLABORATORS_RANKED,
    ORG_RELATED_ORGS_RANKED,
    PERSON_COLLAB_ORGANIZATIONS,
    PERSON_COLLABORATORS_RANKED,
    PERSON_IDS_IN_OWN_ORGS,
    PERSON_INFO_QUERY,
    PERSON_OWN_ORG_VALUES,
    org_members_count_query,
    org_members_query,
    org_publications_count_query,
    org_publications_query,
    org_related_orgs_count_query,
    org_related_orgs_query,
    person_collaborators_count_query,
    person_collaborators_query,
    person_organizations_count_query,
    person_organizations_query,
    person_publications_count_query,
    person_publications_query,
)
from app.schemas.connections import NameSort, PublicationsSort
from app.utils.ttl_cache import TTLCache

# Module-level cache shared across ConnectionsRepository instances (FastAPI creates a
# fresh repo per request, but the cache has to outlive a single request to be useful).
# Keyed on (query_string, frozen_params) — two identical repo calls within the TTL
# window skip Neo4j entirely, which handles the common "right panel loads → pipeline
# fires on the same entity" duplicate-fetch.
_CONNECTIONS_CACHE = TTLCache(
    name="connections",
    ttl_seconds=settings.CONNECTIONS_CACHE_TTL_SECONDS,
    max_entries=settings.CONNECTIONS_CACHE_MAX_ENTRIES,
)

# Batch affiliation lookup for topic-experts (many author ids at once).
_PERSON_ORGANIZATIONS_BATCH = load_cypher("person_organizations_batch.cypher")

# Canonical HAS_TOPIC aggregation — replaces LLM topic mining for research areas.
_PERSON_TOP_TOPICS = load_cypher("person_top_topics.cypher")
_ORG_TOP_TOPICS = load_cypher("org_top_topics.cypher")

# Canonical-topic retrieval (exact Topic name match) + real partner aggregation.
_PERSON_RECENT_BY_TOPIC = load_cypher("person_recent_by_topic.cypher")
_ORG_RECENT_BY_TOPIC = load_cypher("org_recent_by_topic.cypher")
_EXTERNAL_PARTNERS_FOR_OUTPUTS = load_cypher("external_partners_for_outputs.cypher")


def _coerce_shared_pub_count(value: Any) -> int:
    """Parse shared-publication counts from Neo4j (int/Long) for stable sorting."""
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _sort_collaborator_rows_by_shared_pubs_desc(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order collaborator rows by overlap count (desc), then name for deterministic ties."""
    return sorted(
        rows,
        key=lambda row: (
            -_coerce_shared_pub_count(row.get("sharedPubs")),
            (row.get("rawName") or "").lower(),
        ),
    )


def _freeze_param(value: Any) -> Any:
    """Convert param values into hashable cache-key components.

    Lists and dicts aren't hashable but appear among Neo4j params (exclude_categories
    is usually a tuple already, but defensive coercion keeps the cache robust if any
    caller passes a list).
    """
    if isinstance(value, list):
        return ("list", tuple(_freeze_param(v) for v in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted((k, _freeze_param(v)) for k, v in value.items())))
    return value


class ConnectionsRepository:
    """Neo4j data access for entity connection and ranking queries."""

    def __init__(self, driver: DriverDep):
        self._driver = driver

    # _run is the single execution point for all Cypher queries in this repository.
    # A new session is opened per call so concurrent pipeline queries (run via
    # asyncio.to_thread) each get their own connection; Neo4j sessions are not thread-safe.
    # Any Neo4j exception is caught here and re-raised as ConnectionsError so the
    # service layer never needs to handle raw driver exceptions.
    #
    # All queries in this repo are reads, so results are safe to cache. Cache lookup
    # happens before the driver session open; on a hit we never touch Neo4j.
    def _run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        """Execute a Cypher query (with TTL cache) and convert driver errors to domain errors.

        Raises:
            ConnectionsError: If query execution fails for any database reason.
        """
        cache_key = (query, tuple(sorted((k, _freeze_param(v)) for k, v in params.items())))

        def compute() -> list[dict[str, Any]]:
            try:
                with self._driver.session() as session:
                    return session.run(query, **params).data()
            except Exception as exc:
                raise ConnectionsError("Database query failed") from exc

        return _CONNECTIONS_CACHE.get_or_compute(cache_key, compute)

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
        name_filter: str | None = None,
        internal: bool | None = None,
    ) -> list[dict]:
        """Fetch collaborator rows for a person with cursor and sort parameters.

        ``internal`` filters by the Pure rule (True = UU staff, False = external,
        None = both) so the split right-panel groups page independently.
        """
        return self._run(
            person_collaborators_query(sort),
            # Cypher parameters use camelCase to match the convention in the query strings.
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
            nameFilter=name_filter or None,
            internalFilter=internal,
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
        title_filter: str | None = None,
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
            titleFilter=title_filter or None,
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
        title_filter: str | None = None,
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
            titleFilter=title_filter or None,
        )

    def get_person_organizations(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
        name_filter: str | None = None,
        internal: bool | None = None,
    ) -> list[dict]:
        """Fetch a person's affiliated organizations with keyset pagination inputs."""
        return self._run(
            person_organizations_query(sort),
            rootValue=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
            nameFilter=name_filter or None,
            internalFilter=internal,
        )

    def get_org_related_orgs(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
        name_filter: str | None = None,
        internal: bool | None = None,
    ) -> list[dict]:
        """Fetch related organizations for an organization with keyset pagination inputs."""
        return self._run(
            org_related_orgs_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
            nameFilter=name_filter or None,
            internalFilter=internal,
        )

    def get_org_members(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_author_id: str | None,
        name_filter: str | None = None,
    ) -> list[dict]:
        """Fetch organization members with name/id cursor parameters."""
        return self._run(
            org_members_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
            nameFilter=name_filter or None,
            internalFilter=None,
        )

    # Section count helpers — return the raw scalar (≤ count_cap). The service layer
    # decides whether to expose the result as exact or "X+" based on whether it equals
    # count_cap. The cap-then-count cypher lets Neo4j short-circuit on huge orgs.

    def _count_scalar(self, query: str, count_cap: int, **params: Any) -> int:
        rows = self._run(query, countCap=count_cap, **params)
        return int(rows[0]["total"]) if rows else 0

    def count_person_collaborators(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        name_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            person_collaborators_count_query(),
            count_cap,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            nameFilter=name_filter or None,
            internalFilter=None,
        )

    def count_org_members(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            org_members_count_query(),
            count_cap,
            entityId=entity_id,
            nameFilter=name_filter or None,
            internalFilter=None,
        )

    def count_person_organizations(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            person_organizations_count_query(),
            count_cap,
            rootValue=entity_id,
            nameFilter=name_filter or None,
            internalFilter=None,
        )

    def count_org_related_orgs(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            org_related_orgs_count_query(),
            count_cap,
            entityId=entity_id,
            nameFilter=name_filter or None,
            internalFilter=None,
        )

    def count_person_publications(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        year_from: int | None = None,
        year_to: int | None = None,
        title_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            person_publications_count_query(),
            count_cap,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            titleFilter=title_filter or None,
        )

    def count_org_publications(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        year_from: int | None = None,
        year_to: int | None = None,
        title_filter: str | None = None,
    ) -> int:
        return self._count_scalar(
            org_publications_count_query(),
            count_cap,
            entityId=entity_id,
            excludeCategories=exclude_categories,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            titleFilter=title_filter or None,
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
        rows = self._run(
            PERSON_COLLABORATORS_RANKED,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )
        # Enforce count-first ordering in Python so pipelines (e.g. NWO CV) never depend on
        # driver or planner row order when the graph query returns the correct bounded set.
        ordered = _sort_collaborator_rows_by_shared_pubs_desc(rows)
        return ordered[:limit]

    def get_person_profile(self, entity_id: str) -> dict[str, Any]:
        """Fetch a person's enriched profile (departments, affiliation, ORCID presence).

        Reuses ``PERSON_INFO_QUERY`` — the same enrichment fields the /entity/info
        endpoint surfaces — so the LLM context and the UI profile card stay in sync.
        Returns an empty dict when the person is unknown or not yet enriched; callers
        treat every field as optional so a pre-enrichment graph degrades gracefully.

        Returns:
            Dict with keys ``departments`` (list[str]), ``external_organization``
            (str | None), ``is_uu`` (bool), and ``has_orcid`` (bool).
        """
        rows = self._run(PERSON_INFO_QUERY, entityId=entity_id)
        if not rows:
            return {}
        info = rows[0]
        return {
            "departments": sorted(info.get("departments") or []),
            "external_organization": info.get("external_organization") or None,
            "is_uu": bool(info.get("is_uu")),
            "has_orcid": bool(info.get("orcids")),
        }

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
        rows = self._run(
            ORG_EXTERNAL_COLLABORATORS_RANKED,
            entityId=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )
        ordered = _sort_collaborator_rows_by_shared_pubs_desc(rows)
        return ordered[:limit]

    def get_entity_top_topics(
        self,
        entity_id: str,
        *,
        entity_type: str,
        year_from: int | None = None,
        year_to: int | None = None,
        limit: int,
        dois_per_topic: int = 8,
    ) -> list[dict]:
        """Aggregate the entity's top research topics over canonical HAS_TOPIC edges.

        Returns rows ``{topic, n_outputs, relevance, dois}`` ordered by output count.
        The dois list carries the strongest-scoring outputs per topic so callers can
        map topics onto numbered evidence documents.
        """
        query = _PERSON_TOP_TOPICS if entity_type == "person" else _ORG_TOP_TOPICS
        return self._run(
            query,
            entityId=entity_id,
            yearFrom=year_from,
            yearTo=year_to,
            limit=limit,
            doisPerTopic=dois_per_topic,
        )

    def get_recent_outputs_by_canonical_topic(
        self,
        entity_id: str,
        *,
        entity_type: str,
        topic: str,
        year_from: int | None = None,
        year_to: int | None = None,
        limit: int,
    ) -> list[dict]:
        """Recent outputs on an exactly-matching canonical Topic, newest first.

        Empty result means the subject is off-taxonomy; callers fall back to
        vector retrieval (product decision: canonical edge first).
        """
        query = _PERSON_RECENT_BY_TOPIC if entity_type == "person" else _ORG_RECENT_BY_TOPIC
        return self._run(
            query,
            entityId=entity_id,
            topic=topic,
            yearFrom=year_from,
            yearTo=year_to,
            limit=limit,
        )

    def get_external_partners_for_outputs(
        self,
        entity_id: str,
        *,
        dois: list[str],
        limit: int,
    ) -> list[dict]:
        """Real external co-authors on the given outputs, ranked by shared count.

        External follows the Pure rule (is_uu_staff = false). ``dois`` may mix
        normalized DOIs and internal output ids.
        """
        if not dois:
            return []
        return self._run(
            _EXTERNAL_PARTNERS_FOR_OUTPUTS,
            entityId=entity_id,
            dois=dois,
            limit=limit,
        )

    def get_person_own_org_values(self, person_id: str) -> list[str]:
        """Return distinct organisation node `value` strings linked from the person-root.

        When empty, callers treat every other researcher as external to the anchor's
        organisations (product rule for missing affiliation data).
        """
        rows = self._run(PERSON_OWN_ORG_VALUES, personId=person_id)
        if not rows:
            return []
        vals = rows[0].get("own_org_values") or []
        return [v for v in vals if isinstance(v, str) and v]

    def get_person_ids_in_own_orgs(
        self, candidate_ids: list[str], own_org_values: list[str]
    ) -> set[str]:
        """Return the subset of candidate person-root ids that link to any listed organisation.

        Used to drop same-organisation colleagues before ranking external topical matches.
        """
        if not candidate_ids or not own_org_values:
            return set()
        rows = self._run(
            PERSON_IDS_IN_OWN_ORGS,
            candidateIds=candidate_ids,
            ownOrgValues=own_org_values,
        )
        return {
            str(r["internal_id"])
            for r in rows
            if r.get("internal_id") is not None
        }

    def get_organizations_for_author_ids(self, author_ids: list[str]) -> list[dict]:
        """Return affiliation rows (author_id, organization_id, name) for many persons at once.

        Raises:
            ConnectionsError: If the query fails.
        """
        if not author_ids:
            return []
        return self._run(_PERSON_ORGANIZATIONS_BATCH, authorIds=author_ids)
