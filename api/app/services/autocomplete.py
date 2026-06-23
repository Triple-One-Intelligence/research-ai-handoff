# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
import unicodedata
from typing import Annotated

from fastapi import Depends

from app.config import settings
from app.exceptions import InvalidQueryError
from app.repositories.autocomplete import AutocompleteRepository, RankingWeights
from app.schemas.entities import AutocompleteSuggestion, Suggestions
from app.services.interfaces import AbstractAutocompleteService
from app.utils.lucene import build_lucene_query, normalize_query_for_index

log = logging.getLogger(__name__)

AutocompleteRepoDep = Annotated[AutocompleteRepository, Depends()]


def _effective_fulltext_candidate_limit(requested_limit: int) -> int:
    """Combine env-configured cap with safe bounds.

    Keeps candidate fetches large enough for keyword post-filtering to work while
    still guarding Neo4j from extreme request sizes.
    """
    cap = settings.AUTOCOMPLETE_FULLTEXT_CANDIDATE_LIMIT
    return min(max(cap, 50, requested_limit), 2000)


def _ranking_weights() -> RankingWeights:
    return {
        "full_query_exact_weight": settings.AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT,
        "full_query_prefix_weight": settings.AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT,
        "full_query_contains_weight": settings.AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT,
        "first_token_prefix_weight": settings.AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT,
        "keyword_boundary_weight": settings.AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT,
        "keyword_contains_weight": settings.AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT,
        "format_comma_weight": settings.AUTOCOMPLETE_FORMAT_COMMA_WEIGHT,
        "format_space_weight": settings.AUTOCOMPLETE_FORMAT_SPACE_WEIGHT,
        "brevity_short_weight": settings.AUTOCOMPLETE_BREVITY_SHORT_WEIGHT,
        "brevity_medium_weight": settings.AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT,
        "ft_score_multiplier": settings.AUTOCOMPLETE_FT_SCORE_MULTIPLIER,
        "popularity_weight": settings.AUTOCOMPLETE_POPULARITY_WEIGHT,
        "internal_weight": settings.AUTOCOMPLETE_INTERNAL_WEIGHT,
    }


class AutocompleteService(AbstractAutocompleteService):
    def __init__(self, repo: AutocompleteRepoDep):
        self.repo = repo

    def get_suggestions(self, query: str, limit: int = 10) -> Suggestions:
        """Build suggestions from a free-text query using fulltext + keyword filtering.

        Args:
            query: User-entered search text. Must contain at least two characters after trimming.
            limit: Maximum number of result rows requested from the repository query.

        Raises:
            InvalidQueryError: If the cleaned query is shorter than two characters.
            ServiceUnavailable: If Neo4j is temporarily unavailable during query execution.
            AutocompleteError: If the repository fails with a non-connectivity database error.
        """
        cleaned = (query or "").strip()
        if len(cleaned) < 2:
            raise InvalidQueryError("Query must be at least 2 characters long.")

        # Fold diacritics so 'gröne' and 'grone' find the same people; matching
        # runs against the precomputed search_ascii property and the raw names.
        folded = unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode()
        normalized = normalize_query_for_index(folded or cleaned)
        keywords = [kw.lower() for kw in normalized.split() if kw.strip()]
        if not keywords:
            return Suggestions(suggestions=[])

        clean_query = " ".join(keywords)
        lucene_query = build_lucene_query(keywords)

        # Over-fetch: deduplication collapses unmerged name fragments AFTER the
        # query limit, and the final list is recomposed internal-first — both
        # need spare rows so the dropdown always fills up to `limit`.
        fetch_limit = max(limit * 5, 30)
        rows = self.repo.search(
            lucene_query=lucene_query,
            keywords=keywords,
            first_keyword=keywords[0],
            clean_query=clean_query,
            limit=fetch_limit,
            fulltext_candidate_limit=_effective_fulltext_candidate_limit(fetch_limit),
            ranking_weights=_ranking_weights(),
        )

        # Unmerged OpenAlex author fragments produce visually identical rows
        # ("Gerard 't Hooft" twice); keep only the best-ranked entry per
        # (type, folded name). The hidden fragments stay reachable via the
        # canonical entity's collaborator lists.
        #
        # UU entities always rank above external ones in the dropdown — text
        # relevance orders entries only WITHIN each group, so an external with
        # a slightly better score can never push an internal match out of view.
        internal_hits: list[AutocompleteSuggestion] = []
        external_hits: list[AutocompleteSuggestion] = []
        seen_names: set[tuple[str, str]] = set()
        for row in rows:
            row_id = row.get("id")
            display_name = row.get("displayName")
            row_type = row.get("type")
            if not row_id or not display_name:
                log.warning("Autocomplete row missing id or displayName — skipping: %r", row)
                continue
            if row_type not in {"person", "organization"}:
                log.warning("Autocomplete row has unexpected type %r — skipping.", row.get("type"))
                continue
            folded = (
                unicodedata.normalize("NFKD", display_name)
                .encode("ascii", "ignore")
                .decode()
                .lower()
                .replace(".", " ")
            )
            name_key = (str(row_type), " ".join(folded.split()))
            if name_key in seen_names:
                continue
            seen_names.add(name_key)
            suggestion = AutocompleteSuggestion(
                id=row_id,
                type=row_type,
                name=display_name,
                is_internal=bool(row.get("is_internal", True)),
            )
            if suggestion.is_internal:
                internal_hits.append(suggestion)
            else:
                external_hits.append(suggestion)
            if len(internal_hits) >= limit:
                break

        composed = (internal_hits + external_hits)[:limit]
        return Suggestions(suggestions=composed)
