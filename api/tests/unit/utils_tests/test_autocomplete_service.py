# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import MagicMock, patch

import pytest
from neo4j.exceptions import ServiceUnavailable

from app.config import settings
from app.exceptions import AutocompleteError, InvalidQueryError
from app.services.autocomplete import AutocompleteService


# Create an AutocompleteService with a mock repository.
def _service(rows=None, side_effect=None):
    repo = MagicMock()
    if side_effect is not None:
        repo.search.side_effect = side_effect
    else:
        repo.search.return_value = rows or []
    return AutocompleteService(repo=repo)


class TestValidation:
    def test_short_query_raises_invalid_query_error(self):
        with pytest.raises(InvalidQueryError, match="at least 2 characters"):
            _service().get_suggestions("a")

    def test_empty_query_raises_invalid_query_error(self):
        with pytest.raises(InvalidQueryError, match="at least 2 characters"):
            _service().get_suggestions("")

    def test_whitespace_only_raises_invalid_query_error(self):
        with pytest.raises(InvalidQueryError, match="at least 2 characters"):
            _service().get_suggestions("   ")

    def test_none_input_raises_invalid_query_error(self):
        with pytest.raises(InvalidQueryError, match="at least 2 characters"):
            _service().get_suggestions(None)


class TestHappyPath:
    def test_returns_person_suggestions(self):
        result = _service(
            rows=[
                {"id": "p1", "displayName": "Henk Boer", "type": "person"},
            ]
        ).get_suggestions("henk")
        assert len(result.suggestions) == 1
        assert result.suggestions[0].id == "p1"
        assert result.suggestions[0].type == "person"
        assert result.suggestions[0].name == "Henk Boer"

    def test_returns_organization_suggestions(self):
        result = _service(
            rows=[
                {"id": "o1", "displayName": "Utrecht University", "type": "organization"},
            ]
        ).get_suggestions("utrecht")
        assert len(result.suggestions) == 1
        assert result.suggestions[0].id == "o1"
        assert result.suggestions[0].type == "organization"
        assert result.suggestions[0].name == "Utrecht University"

    def test_returns_mixed_results_in_repository_order(self):
        result = _service(
            rows=[
                {"id": "o1", "displayName": "Smith Corp", "type": "organization"},
                {"id": "p1", "displayName": "John Smith", "type": "person"},
            ]
        ).get_suggestions("smith")
        assert [(s.id, s.type, s.name) for s in result.suggestions] == [
            ("o1", "organization", "Smith Corp"),
            ("p1", "person", "John Smith"),
        ]

    def test_empty_result_returns_empty_suggestions(self):
        result = _service(rows=[]).get_suggestions("nobody")
        assert result.suggestions == []


class TestParameters:
    @patch("app.services.autocomplete.settings")
    def test_query_params_passed_correctly(self, mock_settings):
        mock_settings.AUTOCOMPLETE_FULLTEXT_CANDIDATE_LIMIT = 300
        mock_settings.AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT = settings.AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT
        mock_settings.AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT = settings.AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT
        mock_settings.AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT = settings.AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT
        mock_settings.AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT = settings.AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT
        mock_settings.AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT = settings.AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT
        mock_settings.AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT = settings.AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT
        mock_settings.AUTOCOMPLETE_FORMAT_COMMA_WEIGHT = settings.AUTOCOMPLETE_FORMAT_COMMA_WEIGHT
        mock_settings.AUTOCOMPLETE_FORMAT_SPACE_WEIGHT = settings.AUTOCOMPLETE_FORMAT_SPACE_WEIGHT
        mock_settings.AUTOCOMPLETE_BREVITY_SHORT_WEIGHT = settings.AUTOCOMPLETE_BREVITY_SHORT_WEIGHT
        mock_settings.AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT = settings.AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT
        mock_settings.AUTOCOMPLETE_FT_SCORE_MULTIPLIER = settings.AUTOCOMPLETE_FT_SCORE_MULTIPLIER
        svc = _service(rows=[])
        svc.get_suggestions("Henk Boer", limit=5)

        call_kwargs = svc.repo.search.call_args.kwargs
        assert call_kwargs["keywords"] == ["henk", "boer"]
        assert call_kwargs["first_keyword"] == "henk"
        assert call_kwargs["clean_query"] == "henk boer"
        assert "lucene_query" in call_kwargs
        # Over-fetch: dedupe + internal-first composition need spare rows so the
        # dropdown always fills up to the requested limit (5 -> max(5*5, 30)).
        assert call_kwargs["limit"] == 30
        # Under-fetch guard: Neo4j fulltext pre-fetch is at least the configured cap and API limit.
        assert call_kwargs["fulltext_candidate_limit"] == 300
        ranking_weights = call_kwargs["ranking_weights"]
        assert ranking_weights["full_query_exact_weight"] == settings.AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT
        assert ranking_weights["full_query_prefix_weight"] == settings.AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT
        assert ranking_weights["full_query_contains_weight"] == settings.AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT
        assert ranking_weights["first_token_prefix_weight"] == settings.AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT
        assert ranking_weights["keyword_boundary_weight"] == settings.AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT
        assert ranking_weights["keyword_contains_weight"] == settings.AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT
        assert ranking_weights["format_comma_weight"] == settings.AUTOCOMPLETE_FORMAT_COMMA_WEIGHT
        assert ranking_weights["format_space_weight"] == settings.AUTOCOMPLETE_FORMAT_SPACE_WEIGHT
        assert ranking_weights["brevity_short_weight"] == settings.AUTOCOMPLETE_BREVITY_SHORT_WEIGHT
        assert ranking_weights["brevity_medium_weight"] == settings.AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT
        assert ranking_weights["ft_score_multiplier"] == settings.AUTOCOMPLETE_FT_SCORE_MULTIPLIER


class TestErrorHandling:
    def test_service_unavailable_propagates(self):
        with pytest.raises(ServiceUnavailable):
            _service(side_effect=ServiceUnavailable("neo4j down")).get_suggestions("test query")

    def test_runtime_error_propagates(self):
        with pytest.raises(RuntimeError, match="no driver"):
            _service(side_effect=RuntimeError("no driver")).get_suggestions("test query")

    def test_autocomplete_error_propagates(self):
        with pytest.raises(AutocompleteError, match="Autocomplete query failed"):
            _service(side_effect=AutocompleteError("Autocomplete query failed")).get_suggestions("test query")

    def test_unknown_type_is_skipped(self):
        result = _service(
            rows=[
                {"id": "x1", "displayName": "Thing", "type": "alien"},
            ]
        ).get_suggestions("test")
        assert result.suggestions == []


class TestEdgeCases:
    def test_whitespace_tokens_return_empty(self):
        result = _service(rows=[]).get_suggestions("  ab  ")
        assert result.suggestions == []
