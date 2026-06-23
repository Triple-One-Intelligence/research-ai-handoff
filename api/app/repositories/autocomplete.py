# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import TypedDict

from neo4j.exceptions import ServiceUnavailable

from app.exceptions import AutocompleteError
from app.repositories.cypher import load as load_cypher
from app.repositories.driver import DriverDep

_AUTOCOMPLETE_CYPHER = load_cypher("autocomplete_search.cypher")


class RankingWeights(TypedDict):
    full_query_exact_weight: float
    full_query_prefix_weight: float
    full_query_contains_weight: float
    first_token_prefix_weight: float
    keyword_boundary_weight: float
    keyword_contains_weight: float
    format_comma_weight: float
    format_space_weight: float
    brevity_short_weight: float
    brevity_medium_weight: float
    ft_score_multiplier: float
    popularity_weight: float
    internal_weight: float


class AutocompleteRepository:
    def __init__(self, driver: DriverDep):
        self._driver = driver

    def search(
        self,
        *,
        lucene_query: str,
        keywords: list[str],
        first_keyword: str,
        clean_query: str,
        limit: int,
        fulltext_candidate_limit: int,
        ranking_weights: RankingWeights,
    ) -> list[dict]:
        """Run the autocomplete Cypher query and return raw rows.

        Args:
            keywords: Lowercased query tokens used for post-fulltext matching.
            first_keyword: First token, used by Cypher for prefix-focused ranking.
            fulltext_candidate_limit: Cap for pre-filter rows from Neo4j fulltext index.

        Raises:
            ServiceUnavailable: Re-raised unchanged when Neo4j cannot be reached.
            AutocompleteError: Wrapped error for other query/session failures.
        """
        try:
            with self._driver.session() as session:
                return session.run(
                    _AUTOCOMPLETE_CYPHER,
                    luceneQuery=lucene_query,
                    keywords=keywords,
                    firstKeyword=first_keyword,
                    cleanQuery=clean_query,
                    limit=limit,
                    fulltextCandidateLimit=fulltext_candidate_limit,
                    # The person_name/org_name fulltext index names are baked into the
                    # query — they are fixed schema artifacts, not runtime configuration.
                    fullQueryExactWeight=ranking_weights["full_query_exact_weight"],
                    fullQueryPrefixWeight=ranking_weights["full_query_prefix_weight"],
                    fullQueryContainsWeight=ranking_weights["full_query_contains_weight"],
                    firstTokenPrefixWeight=ranking_weights["first_token_prefix_weight"],
                    keywordBoundaryWeight=ranking_weights["keyword_boundary_weight"],
                    keywordContainsWeight=ranking_weights["keyword_contains_weight"],
                    formatCommaWeight=ranking_weights["format_comma_weight"],
                    formatSpaceWeight=ranking_weights["format_space_weight"],
                    brevityShortWeight=ranking_weights["brevity_short_weight"],
                    brevityMediumWeight=ranking_weights["brevity_medium_weight"],
                    ftScoreMultiplier=ranking_weights["ft_score_multiplier"],
                    popularityWeight=ranking_weights["popularity_weight"],
                    internalWeight=ranking_weights["internal_weight"],
                ).data()
        except ServiceUnavailable:
            raise  # propagate as-is so callers can distinguish connectivity loss from query failure
        except Exception as exc:
            raise AutocompleteError("Autocomplete query failed") from exc
