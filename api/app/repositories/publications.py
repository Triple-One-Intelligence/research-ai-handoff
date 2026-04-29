# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.exceptions import PublicationsError
from app.repositories.cypher import load as load_cypher
from app.repositories.driver import VECTOR_INDEX_NAME, DriverDep
from app.schemas.ai import EntityRef

# Over-fetch from the vector index by this factor before filtering by entity,
# because entity filtering (person/org scope) can discard most candidates.
VECTOR_SEARCH_MULTIPLIER = 25

_PERSON_SIMILAR_PUBLICATIONS = load_cypher("person_similar_publications.cypher")
_ORG_SIMILAR_PUBLICATIONS = load_cypher("org_similar_publications.cypher")
_ABSTRACTS_BY_DOI = load_cypher("abstracts_by_doi.cypher")


class PublicationsRepository:
    def __init__(self, driver: DriverDep):
        self._driver = driver

    def _run(self, query: str, **params) -> list[dict]:
        """Execute a publications query and normalize database failures.

        Raises:
            PublicationsError: If Neo4j query execution fails.
        """
        try:
            with self._driver.session() as session:
                return session.run(query, **params).data()
        except Exception as exc:
            raise PublicationsError("Database query failed") from exc

    def find_similar_by_vector(
        self,
        embedding: list[float],
        entity: EntityRef,
        top_k: int,
        fetch_limit: int | None = None,
    ) -> list[dict]:
        """Return up to `fetch_limit` (or `top_k` if unset) similar publications, each
        including the raw similarity `score` so callers can apply a threshold and any
        post-filters (year range, etc.) in Python without re-running the vector query.
        `fetch_limit` lets callers over-fetch when a post-filter will drop some rows.

        Raises:
            PublicationsError: If the vector search query fails.
        """
        query = _PERSON_SIMILAR_PUBLICATIONS if entity.type == "person" else _ORG_SIMILAR_PUBLICATIONS
        effective_limit = fetch_limit if fetch_limit is not None else top_k
        rows = self._run(
            query,
            indexName=VECTOR_INDEX_NAME,
            searchK=top_k * VECTOR_SEARCH_MULTIPLIER,
            prompt_embedding=embedding,
            entityId=entity.id,
            limit=effective_limit,
        )
        return [
            {
                "doi": row["doi"],
                "title": row["title"],
                "year": row["year"],
                "category": row["category"],
                "abstract": row["abstract"],
                "score": row["score"],
            }
            for row in rows
        ]

    def find_abstracts_by_doi(self, dois: list[str]) -> dict[str, str]:
        """Fetch known abstracts keyed by DOI for the requested list.

        Raises:
            PublicationsError: If the abstracts query fails.
        """
        if not dois:
            return {}
        rows = self._run(_ABSTRACTS_BY_DOI, dois=dois)
        return {row["doi"]: row["abstract"] for row in rows}
