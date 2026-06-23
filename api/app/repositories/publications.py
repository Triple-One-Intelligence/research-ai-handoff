# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.config import settings
from app.exceptions import PublicationsError
from app.repositories.cypher import load as load_cypher
from app.repositories.driver import VECTOR_INDEX_NAME, DriverDep
from app.schemas.ai import EntityRef
from app.utils.formatters import clean_name, clean_title
from app.utils.text import clean_abstract, clean_markup
from app.utils.lucene import build_lucene_query, normalize_query_for_index
from app.utils.pagination import parse_year

# Over-fetch from the vector index by this factor before filtering by entity,
# because entity filtering (person/org scope) can discard most candidates.
VECTOR_SEARCH_MULTIPLIER = 25

_PERSON_SIMILAR_PUBLICATIONS = load_cypher("person_similar_publications.cypher")
_ORG_SIMILAR_PUBLICATIONS = load_cypher("org_similar_publications.cypher")
_GLOBAL_SIMILAR_PUBLICATIONS = load_cypher("global_similar_publications.cypher")
_PERSON_FULLTEXT_SIMILAR = load_cypher("fulltext_similar_person.cypher")
_ORG_FULLTEXT_SIMILAR = load_cypher("fulltext_similar_org.cypher")
_GLOBAL_FULLTEXT_SIMILAR = load_cypher("fulltext_similar_global.cypher")
_ORG_TOPIC_EXPERT_EDGES = load_cypher("org_topic_expert_edges.cypher")
_PERSON_DISPLAY_NAMES_BATCH = load_cypher("person_display_names_batch.cypher")
_ABSTRACTS_BY_DOI = load_cypher("abstracts_by_doi.cypher")
_PUBLICATION_DETAILS = load_cypher("publication_details_by_doi.cypher")
_PUBLICATION_AUTHORS = load_cypher("publication_authors_by_doi.cypher")
_PUBLICATION_AUTHOR_ROOTS_FOR_DOIS = load_cypher("publication_author_roots_for_dois.cypher")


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
        *,
        search_k_multiplier: int | None = None,
    ) -> list[dict]:
        """Return up to `fetch_limit` (or `top_k` if unset) similar publications, each
        including the raw similarity `score` so callers can apply a threshold and any
        post-filters (year range, etc.) in Python without re-running the vector query.
        `fetch_limit` lets callers over-fetch when a post-filter will drop some rows.
        ``search_k_multiplier`` scales how many vector-index candidates Neo4j retrieves
        before entity filtering (defaults to ``VECTOR_SEARCH_MULTIPLIER``).

        Raises:
            PublicationsError: If the vector search query fails.
        """
        query = _PERSON_SIMILAR_PUBLICATIONS if entity.type == "person" else _ORG_SIMILAR_PUBLICATIONS
        effective_limit = fetch_limit if fetch_limit is not None else top_k
        mult = search_k_multiplier if search_k_multiplier is not None else VECTOR_SEARCH_MULTIPLIER
        rows = self._run(
            query,
            indexName=VECTOR_INDEX_NAME,
            searchK=top_k * mult,
            prompt_embedding=embedding,
            entityId=entity.id,
            limit=effective_limit,
            weakPenalty=settings.WEAK_EMBEDDING_SCORE_FACTOR,
        )
        return [
            {
                "doi": row["doi"],
                "title": clean_title(row["title"]),
                "year": row["year"],
                "category": row["category"],
                "abstract": clean_abstract(row["abstract"]),
                "venue": clean_markup(row.get("venue")),
                "has_abstract": bool(row.get("has_abstract")),
                "score": row["score"],
            }
            for row in rows
        ]

    def find_similar_by_vector_global(
        self,
        embedding: list[float],
        *,
        top_k: int,
        fetch_limit: int | None = None,
        exclude_dois: tuple[str, ...] | list[str] = (),
    ) -> list[dict]:
        """Vector search across all indexed publications, optionally excluding DOIs.

        `top_k` scales `searchK` via `VECTOR_SEARCH_MULTIPLIER` like the scoped queries;
        `fetch_limit` caps how many rows are returned after ordering by similarity score.
        """
        effective_limit = fetch_limit if fetch_limit is not None else top_k
        exclude = list(exclude_dois) if exclude_dois else []
        rows = self._run(
            _GLOBAL_SIMILAR_PUBLICATIONS,
            indexName=VECTOR_INDEX_NAME,
            searchK=top_k * VECTOR_SEARCH_MULTIPLIER,
            prompt_embedding=embedding,
            excludeDois=exclude,
            limit=effective_limit,
            weakPenalty=settings.WEAK_EMBEDDING_SCORE_FACTOR,
        )
        return [
            {
                "doi": row["doi"],
                "title": clean_title(row["title"]),
                "year": row["year"],
                "category": row["category"],
                "abstract": clean_abstract(row["abstract"]),
                "venue": clean_markup(row.get("venue")),
                "has_abstract": bool(row.get("has_abstract")),
                "score": row["score"],
            }
            for row in rows
        ]

    def find_similar_by_fulltext(
        self,
        query_text: str,
        *,
        entity: EntityRef | None = None,
        top_k: int,
    ) -> list[dict]:
        """Lexical (BM25) retrieval over the output_text fulltext index.

        The lexical leg of hybrid retrieval: exact-vocabulary matches that a HyDE
        embedding can drift away from. ``entity=None`` searches globally; rows carry
        the Lucene score under ``score`` (not comparable to cosine similarities —
        callers fuse by rank, not by score).

        Raises:
            PublicationsError: If the fulltext query fails.
        """
        keywords = [kw.lower() for kw in normalize_query_for_index(query_text).split() if kw.strip()]
        if not keywords:
            return []
        if entity is None:
            query = _GLOBAL_FULLTEXT_SIMILAR
        elif entity.type == "person":
            query = _PERSON_FULLTEXT_SIMILAR
        else:
            query = _ORG_FULLTEXT_SIMILAR
        rows = self._run(
            query,
            luceneQuery=build_lucene_query(keywords),
            entityId=entity.id if entity is not None else None,
            limit=top_k,
        )
        return [
            {
                "doi": row["doi"],
                "title": clean_title(row["title"]),
                "year": row["year"],
                "category": row["category"],
                "abstract": clean_abstract(row["abstract"]),
                "venue": clean_markup(row.get("venue")),
                "has_abstract": bool(row.get("has_abstract")),
                "score": row["score"],
            }
            for row in rows
        ]

    def find_author_roots_for_dois(self, dois: list[str]) -> list[dict]:
        """Return rows `{doi, author_id, rawName}` for all person-roots on the given DOIs.

        Empty input short-circuits so callers avoid a useless round-trip.
        """
        if not dois:
            return []
        rows = self._run(_PUBLICATION_AUTHOR_ROOTS_FOR_DOIS, dois=dois)
        return [
            {
                "doi": row["doi"],
                "author_id": row["author_id"],
                "rawName": row.get("rawName"),
            }
            for row in rows
            if row.get("doi") and row.get("author_id")
        ]

    def find_org_topic_expert_edges(
        self,
        organization_id: str,
        rows: list[dict],
        *,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict]:
        """Resolve organisation members who authored the given scored publications.

        Each entry in `rows` must include ``doi`` and ``score`` as returned from vector search.

        Raises:
            PublicationsError: If the query fails.
        """
        if not rows:
            return []
        raw = self._run(
            _ORG_TOPIC_EXPERT_EDGES,
            entityId=organization_id,
            rows=rows,
            excludeCategories=list(exclude_categories),
        )
        return [
            {
                "author_id": row["author_id"],
                "doi": row["doi"],
                "score": float(row["score"]),
                "title": clean_title(row.get("title")),
            }
            for row in raw
        ]

    def find_display_names_batch(self, author_ids: list[str]) -> dict[str, str]:
        """Resolve display names for person-root ids using FULL_NAME preference rules.

        Raises:
            PublicationsError: If the query fails.
        """
        if not author_ids:
            return {}
        rows = self._run(_PERSON_DISPLAY_NAMES_BATCH, authorIds=author_ids)
        return {row["author_id"]: row["rawName"] for row in rows if row.get("rawName")}

    def find_details_by_doi(self, doi: str) -> dict | None:
        """Return full publication details (title, year, category, abstract, authors) for a DOI.

        Raises:
            PublicationsError: If either query fails.
        """
        rows = self._run(_PUBLICATION_DETAILS, doi=doi)
        if not rows:
            return None
        row = rows[0]
        author_rows = self._run(_PUBLICATION_AUTHORS, doi=doi)
        return {
            "doi": row["doi"],
            "title": clean_title(row.get("title")),
            "year": parse_year(row.get("year")),
            "category": row.get("category"),
            "abstract": clean_abstract(row.get("abstract")),
            "authors": [
                name
                for r in author_rows
                if (name := clean_name(r.get("author")))
            ],
        }

    def find_abstracts_by_doi(self, dois: list[str]) -> dict[str, str]:
        """Fetch known abstracts keyed by DOI for the requested list.

        Raises:
            PublicationsError: If the abstracts query fails.
        """
        if not dois:
            return {}
        rows = self._run(_ABSTRACTS_BY_DOI, dois=dois)
        return {row["doi"]: row["abstract"] for row in rows}
