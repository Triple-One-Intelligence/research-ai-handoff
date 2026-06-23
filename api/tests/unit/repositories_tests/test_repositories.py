# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import MagicMock

import pytest
from neo4j.exceptions import ServiceUnavailable

from app.config import settings
from app.exceptions import AutocompleteError, ConnectionsError, PublicationsError
from app.repositories import autocomplete as autocomplete_repo_module
from app.repositories.autocomplete import AutocompleteRepository
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import VECTOR_SEARCH_MULTIPLIER, PublicationsRepository
from app.schemas.ai import EntityRef


def _ranking_weight_kwargs() -> dict[str, dict[str, float]]:
    return {
        "ranking_weights": {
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
    }


def _driver_multi(*row_sets):
    """Return a mock driver that yields different rows for each consecutive _run() call."""
    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
    mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)
    results = []
    for rows in row_sets:
        r = MagicMock()
        r.data.return_value = rows
        results.append(r)
    mock_session.run.side_effect = results
    mock_driver._mock_session = mock_session
    return mock_driver


def _driver(rows=None, side_effect=None):
    mock_driver = MagicMock()
    mock_session = MagicMock()
    result = MagicMock()
    mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
    mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)
    if side_effect is not None:
        mock_session.run.side_effect = side_effect
    else:
        result.data.return_value = rows or []
        mock_session.run.return_value = result
    # Expose the inner session so tests can assert on run() calls.
    mock_driver._mock_session = mock_session
    return mock_driver


# --- AutocompleteRepository ---


class TestAutocompleteRepository:
    def test_returns_rows_from_driver(self):
        rows = [{"id": "p1", "displayName": "Jan Jansen", "type": "person", "bestScore": 100}]
        repo = AutocompleteRepository(driver=_driver(rows))
        result = repo.search(
            lucene_query="jan*",
            keywords=["jan"],
            first_keyword="jan",
            clean_query="jan",
            limit=10,
            fulltext_candidate_limit=300,
            **_ranking_weight_kwargs(),
        )
        assert result == rows

    def test_propagates_service_unavailable(self):
        repo = AutocompleteRepository(driver=_driver(side_effect=ServiceUnavailable("down")))
        with pytest.raises(ServiceUnavailable):
            repo.search(
                lucene_query="jan*",
                keywords=["jan"],
                first_keyword="jan",
                clean_query="jan",
                limit=10,
                fulltext_candidate_limit=300,
                **_ranking_weight_kwargs(),
            )

    def test_wraps_other_exceptions_as_autocomplete_error(self):
        repo = AutocompleteRepository(driver=_driver(side_effect=RuntimeError("boom")))
        with pytest.raises(AutocompleteError):
            repo.search(
                lucene_query="jan*",
                keywords=["jan"],
                first_keyword="jan",
                clean_query="jan",
                limit=10,
                fulltext_candidate_limit=300,
                **_ranking_weight_kwargs(),
            )

    def test_uses_weighted_relevance_score_ranking_query(self):
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        assert "relevanceScore" in query
        assert "ftScore * $ftScoreMultiplier" in query
        assert "dbCleanName = $cleanQuery THEN $fullQueryExactWeight" in query
        assert "dbCleanName STARTS WITH $cleanQuery THEN $fullQueryPrefixWeight" in query
        assert "dbCleanName CONTAINS $cleanQuery THEN $fullQueryContainsWeight" in query

    def test_no_longer_uses_legacy_bucket_scoring_order(self):
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        assert "ORDER BY matchScore DESC, formatScore DESC, size(name) DESC" not in query
        assert "WHEN dbCleanName = $cleanQuery THEN 100" not in query

    def test_ranking_contract_prioritizes_match_quality_then_tie_breakers(self):
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        # Contract: ranking is score-driven first, then a deterministic name tie-breaker.
        # Names are canonical now, so the old per-group display-name selection is gone.
        assert "ORDER BY relevanceScore DESC, displayName ASC" in query

    def test_ranking_contract_prefers_token_boundary_matches(self):
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        # Contract: token starts at beginning or after whitespace outrank generic contains.
        boundary_match = (
            "dbCleanName STARTS WITH k OR dbCleanName CONTAINS (' ' + k) THEN $keywordBoundaryWeight"
        )
        generic_contains = "WHEN dbCleanName CONTAINS k THEN $keywordContainsWeight"
        assert boundary_match in query
        assert generic_contains in query

    def test_ranking_contract_uses_full_query_then_first_token_signal(self):
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        full_query_exact = "WHEN dbCleanName = $cleanQuery THEN $fullQueryExactWeight"
        first_token_at_start = "WHEN dbCleanName STARTS WITH $firstKeyword THEN $firstTokenPrefixWeight"
        assert full_query_exact in query
        assert first_token_at_start in query

    def test_passes_ranking_weights_as_query_parameters(self):
        mock_driver = _driver([])
        repo = AutocompleteRepository(driver=mock_driver)
        repo.search(
            lucene_query="jan*",
            keywords=["jan"],
            first_keyword="jan",
            clean_query="jan",
            limit=10,
            fulltext_candidate_limit=300,
            **_ranking_weight_kwargs(),
        )
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["fullQueryExactWeight"] == settings.AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT
        assert kw["fullQueryPrefixWeight"] == settings.AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT
        assert kw["fullQueryContainsWeight"] == settings.AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT
        assert kw["firstTokenPrefixWeight"] == settings.AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT
        assert kw["keywordBoundaryWeight"] == settings.AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT
        assert kw["keywordContainsWeight"] == settings.AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT
        assert kw["formatCommaWeight"] == settings.AUTOCOMPLETE_FORMAT_COMMA_WEIGHT
        assert kw["formatSpaceWeight"] == settings.AUTOCOMPLETE_FORMAT_SPACE_WEIGHT
        assert kw["brevityShortWeight"] == settings.AUTOCOMPLETE_BREVITY_SHORT_WEIGHT
        assert kw["brevityMediumWeight"] == settings.AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT
        assert kw["ftScoreMultiplier"] == settings.AUTOCOMPLETE_FT_SCORE_MULTIPLIER
        assert kw["popularityWeight"] == settings.AUTOCOMPLETE_POPULARITY_WEIGHT
        assert kw["internalWeight"] == settings.AUTOCOMPLETE_INTERNAL_WEIGHT

    def test_externals_searchable_but_internal_boosted(self):
        # Externals are findable (product decision 2026-06-10, reversing V26J-327's
        # search exclusion) but internal entities get a flat ranking bonus and the
        # response carries is_internal for the dropdown marker.
        query = autocomplete_repo_module._AUTOCOMPLETE_CYPHER
        assert "WHERE node:Person" in query
        assert "$internalWeight" in query
        assert "is_internal" in query
        assert "db.index.fulltext.queryNodes('person_name', $luceneQuery)" in query
        assert "db.index.fulltext.queryNodes('org_name', $luceneQuery)" in query


# --- ConnectionsRepository ---


class TestConnectionsRepository:
    def test_run_wraps_exceptions_as_connections_error(self):
        repo = ConnectionsRepository(driver=_driver(side_effect=RuntimeError("db error")))
        with pytest.raises(ConnectionsError):
            repo._run("MATCH (n) RETURN n")

    def test_get_person_collaborators_passes_params(self):
        mock_driver = _driver([])
        repo = ConnectionsRepository(driver=mock_driver)
        repo.get_person_collaborators(
            "person-1",
            sort="name_asc",
            limit=10,
            cursor_name=None,
            cursor_author_id=None,
        )
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["rootValue"] == "person-1"
        assert kw["limit"] == 10
        assert kw["cursorName"] is None

    def test_get_org_members_uses_entity_id(self):
        mock_driver = _driver([])
        repo = ConnectionsRepository(driver=mock_driver)
        repo.get_org_members("org-1", sort="name_desc", limit=5, cursor_name=None, cursor_author_id=None)
        assert mock_driver._mock_session.run.call_args.kwargs["entityId"] == "org-1"

    def test_get_person_publications_passes_cursor_and_year_params(self):
        mock_driver = _driver([])
        repo = ConnectionsRepository(driver=mock_driver)
        repo.get_person_publications(
            "p1",
            sort="title_asc",
            limit=10,
            dedup_year_fallback=-1,
            year_fallback=999999,
            year_from=2010,
            year_to=2020,
            cursor_has_year="1",
            cursor_year=None,
            cursor_key="title:abc",
            cursor_doi="10.1/a",
        )
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["publicationYearFrom"] == 2010
        assert kw["publicationYearTo"] == 2020
        assert kw["cursorKey"] == "title:abc"
        assert kw["cursorDoi"] == "10.1/a"

    # Org publications use $entityId, not $rootValue — a naming inconsistency in the queries
    # that is easy to regress if someone copies a person query as a starting point.
    def test_get_org_publications_uses_entity_id_not_root_value(self):
        mock_driver = _driver([])
        repo = ConnectionsRepository(driver=mock_driver)
        repo.get_org_publications(
            "org-1",
            sort="year_desc",
            limit=5,
            dedup_year_fallback=-1,
            year_fallback=999999,
            year_from=None,
            year_to=None,
            cursor_has_year=None,
            cursor_year=None,
            cursor_key=None,
            cursor_doi=None,
        )
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["entityId"] == "org-1"
        assert "rootValue" not in kw

    @pytest.mark.parametrize(
        "method,args,filter_kw,param_name,param_value",
        [
            (
                "count_person_collaborators",
                ("p1",),
                {"name_filter": "ada"},
                "nameFilter",
                "ada",
            ),
            (
                "count_org_members",
                ("org-1",),
                {"name_filter": "grace"},
                "nameFilter",
                "grace",
            ),
            (
                "count_person_organizations",
                ("p1",),
                {"name_filter": "uu"},
                "nameFilter",
                "uu",
            ),
            (
                "count_org_related_orgs",
                ("org-1",),
                {"name_filter": "science"},
                "nameFilter",
                "science",
            ),
            (
                "count_person_publications",
                ("p1",),
                {"title_filter": "graph"},
                "titleFilter",
                "graph",
            ),
            (
                "count_org_publications",
                ("org-1",),
                {"title_filter": "network"},
                "titleFilter",
                "network",
            ),
        ],
    )
    def test_count_methods_forward_filter_params(
        self,
        method,
        args,
        filter_kw,
        param_name,
        param_value,
    ):
        mock_driver = _driver([{"total": 0}])
        repo = ConnectionsRepository(driver=mock_driver)
        getattr(repo, method)(*args, count_cap=501, **filter_kw)
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["countCap"] == 501
        assert kw[param_name] == param_value

    def test_get_person_own_org_values_filters_nulls(self):
        mock_driver = _driver([{"own_org_values": ["o1", None, "o2"]}])
        repo = ConnectionsRepository(driver=mock_driver)
        assert repo.get_person_own_org_values("p1") == ["o1", "o2"]
        assert mock_driver._mock_session.run.call_args.kwargs["personId"] == "p1"

    def test_get_person_ids_in_own_orgs_short_circuits_without_db(self):
        mock_driver = _driver([])
        repo = ConnectionsRepository(driver=mock_driver)
        assert repo.get_person_ids_in_own_orgs([], ["o1"]) == set()
        assert repo.get_person_ids_in_own_orgs(["p1"], []) == set()
        mock_driver.session.assert_not_called()

    def test_get_person_ids_in_own_orgs_returns_internal_ids(self):
        mock_driver = _driver([{"internal_id": "a"}, {"internal_id": "b"}])
        repo = ConnectionsRepository(driver=mock_driver)
        result = repo.get_person_ids_in_own_orgs(["p1", "p2"], ["o1"])
        assert result == {"a", "b"}
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["candidateIds"] == ["p1", "p2"]
        assert kw["ownOrgValues"] == ["o1"]


# --- PublicationsRepository ---


class TestPublicationsRepository:
    def test_run_wraps_exceptions_as_publications_error(self):
        repo = PublicationsRepository(driver=_driver(side_effect=RuntimeError("db error")))
        with pytest.raises(PublicationsError):
            repo._run("MATCH (n) RETURN n")

    def test_find_abstracts_by_doi_empty_input_skips_db(self):
        mock_driver = _driver()
        repo = PublicationsRepository(driver=mock_driver)
        assert repo.find_abstracts_by_doi([]) == {}
        mock_driver.session.assert_not_called()

    def test_find_abstracts_by_doi_maps_rows(self):
        rows = [
            {"doi": "10.1/a", "abstract": "Abstract A"},
            {"doi": "10.1/b", "abstract": "Abstract B"},
        ]
        repo = PublicationsRepository(driver=_driver(rows))
        result = repo.find_abstracts_by_doi(["10.1/a", "10.1/b"])
        assert result == {"10.1/a": "Abstract A", "10.1/b": "Abstract B"}

    def test_find_similar_by_vector_extracts_fields(self):
        rows = [{
            "doi": "10.1/x", "title": "Paper", "year": 2024,
            "category": "article", "abstract": "text", "score": 0.87,
        }]
        repo = PublicationsRepository(driver=_driver(rows))
        entity = EntityRef(id="p1", type="person", label="Test")
        result = repo.find_similar_by_vector([0.1], entity, top_k=1)
        assert result == [{
            "doi": "10.1/x", "title": "Paper", "year": 2024,
            "category": "article", "abstract": "text",
            "venue": None, "has_abstract": False, "score": 0.87,
        }]

    def test_find_similar_by_vector_uses_fetch_limit_when_provided(self):
        mock_driver = _driver([])
        repo = PublicationsRepository(driver=mock_driver)
        entity = EntityRef(id="p1", type="person", label="Test")
        repo.find_similar_by_vector([0.1], entity, top_k=10, fetch_limit=250)
        assert mock_driver._mock_session.run.call_args.kwargs["limit"] == 250

    def test_find_similar_by_vector_passes_entity_id_and_limit(self):
        mock_driver = _driver([])
        repo = PublicationsRepository(driver=mock_driver)
        entity = EntityRef(id="p1", type="person", label="Test")
        repo.find_similar_by_vector([0.1, 0.2], entity, top_k=5)
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["entityId"] == "p1"
        assert kw["limit"] == 5

    def test_find_similar_by_vector_overfetches_by_multiplier(self):
        mock_driver = _driver([])
        repo = PublicationsRepository(driver=mock_driver)
        entity = EntityRef(id="p1", type="person", label="Test")
        repo.find_similar_by_vector([0.1], entity, top_k=10)
        assert mock_driver._mock_session.run.call_args.kwargs["searchK"] == 10 * VECTOR_SEARCH_MULTIPLIER

    def test_find_similar_by_vector_uses_different_query_for_org(self):
        # Both queries are called with the same params but different Cypher text.
        # Run both entity types and confirm the query string differs.
        driver_p = _driver([])
        driver_o = _driver([])
        person = EntityRef(id="p1", type="person", label="P")
        org = EntityRef(id="o1", type="organization", label="O")
        PublicationsRepository(driver=driver_p).find_similar_by_vector([0.1], person, top_k=1)
        PublicationsRepository(driver=driver_o).find_similar_by_vector([0.1], org, top_k=1)
        person_query = driver_p._mock_session.run.call_args.args[0]
        org_query = driver_o._mock_session.run.call_args.args[0]
        assert person_query != org_query

    def test_find_details_by_doi_returns_none_when_not_found(self):
        repo = PublicationsRepository(driver=_driver([]))
        assert repo.find_details_by_doi("10.9999/missing") is None

    def test_find_details_by_doi_returns_full_data(self):
        details_rows = [{"doi": "10.1/a", "title": "Paper A", "year": "2023", "category": "article", "abstract": "Some text"}]
        author_rows = [{"author": "Smith, J"}, {"author": "Doe, A"}]
        repo = PublicationsRepository(driver=_driver_multi(details_rows, author_rows))
        result = repo.find_details_by_doi("10.1/a")
        assert result["doi"] == "10.1/a"
        assert result["title"] == "Paper A"
        assert result["year"] == 2023
        assert result["category"] == "article"
        assert result["abstract"] == "Some text"
        assert result["authors"] == ["Smith, J", "Doe, A"]

    def test_find_details_by_doi_returns_empty_authors_when_none(self):
        details_rows = [{"doi": "10.1/b", "title": "Solo Paper", "year": "2021", "category": "article", "abstract": None}]
        repo = PublicationsRepository(driver=_driver_multi(details_rows, []))
        result = repo.find_details_by_doi("10.1/b")
        assert result["authors"] == []

    def test_find_details_by_doi_passes_doi_to_both_queries(self):
        details_rows = [{"doi": "10.1/c", "title": "T", "year": None, "category": None, "abstract": None}]
        mock_driver = _driver_multi(details_rows, [])
        repo = PublicationsRepository(driver=mock_driver)
        repo.find_details_by_doi("10.1/c")
        calls = mock_driver._mock_session.run.call_args_list
        assert len(calls) == 2
        assert all(c.kwargs["doi"] == "10.1/c" for c in calls)

    def test_find_details_by_doi_filters_blank_author_names(self):
        details_rows = [{"doi": "10.1/d", "title": "T", "year": None, "category": None, "abstract": None}]
        author_rows = [{"author": "Smith, J"}, {"author": ""}, {"author": None}]
        repo = PublicationsRepository(driver=_driver_multi(details_rows, author_rows))
        result = repo.find_details_by_doi("10.1/d")
        assert result["authors"] == ["Smith, J"]

    def test_find_details_by_doi_strips_uuid_suffix_from_author_names(self):
        details_rows = [{"doi": "10.1/e", "title": "T", "year": None, "category": None, "abstract": None}]
        author_rows = [{"author": "Smith, J#abc-123-uuid"}]
        repo = PublicationsRepository(driver=_driver_multi(details_rows, author_rows))
        result = repo.find_details_by_doi("10.1/e")
        assert result["authors"] == ["Smith, J"]

    def test_find_similar_by_vector_global_passes_params(self):
        mock_driver = _driver([])
        repo = PublicationsRepository(driver=mock_driver)
        repo.find_similar_by_vector_global(
            [0.1, 0.2],
            top_k=11,
            fetch_limit=99,
            exclude_dois=("10.1/a", "10.1/b"),
        )
        kw = mock_driver._mock_session.run.call_args.kwargs
        assert kw["searchK"] == 11 * VECTOR_SEARCH_MULTIPLIER
        assert kw["limit"] == 99
        assert kw["excludeDois"] == ["10.1/a", "10.1/b"]

    def test_find_author_roots_for_dois_empty_skips_db(self):
        mock_driver = _driver()
        repo = PublicationsRepository(driver=mock_driver)
        assert repo.find_author_roots_for_dois([]) == []
        mock_driver.session.assert_not_called()

    def test_find_author_roots_for_dois_maps_rows(self):
        rows = [
            {"doi": "10.1/x", "author_id": "p1", "rawName": "Doe, J."},
            {"doi": "10.1/x", "author_id": "p2", "rawName": "Roe, R."},
        ]
        repo = PublicationsRepository(driver=_driver(rows))
        result = repo.find_author_roots_for_dois(["10.1/x"])
        assert result == rows
