# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import pytest

from app.repositories.queries import (
    _assemble,
    _keyset_cursor,
    _keyset_order,
    _name_sort_ascending,
    _publications_cursor,
    _publications_order,
    org_members_query,
    org_publications_query,
    org_related_orgs_query,
    person_collaborators_query,
    person_organizations_query,
    person_publications_query,
)


def test_name_sort_is_ascending():
    assert _name_sort_ascending("name_asc") is True
    assert _name_sort_ascending("name_desc") is False


def test_assemble_joins_non_empty_parts_with_trailing_newline():
    query = _assemble("MATCH (n)", "", "RETURN n")
    assert query == "MATCH (n)\nRETURN n\n"


@pytest.mark.parametrize(
    "sort,expected_operator",
    [("name_asc", ">"), ("name_desc", "<")],
)
def test_keyset_cursor_uses_expected_operator(sort, expected_operator):
    clause = _keyset_cursor(
        sort,
        sort_col="sortName",
        id_col="author_id",
        sort_param="$cursorName",
        id_param="$cursorAuthorId",
    )
    assert f"OR sortName {expected_operator} $cursorName" in clause
    assert f"(sortName = $cursorName AND author_id {expected_operator} $cursorAuthorId)" in clause


@pytest.mark.parametrize(
    "sort,expected_direction",
    [("name_asc", "ASC"), ("name_desc", "DESC")],
)
def test_keyset_order_uses_expected_direction(sort, expected_direction):
    order = _keyset_order(sort, sort_col="sortName", id_col="author_id")
    assert order == f"ORDER BY sortName {expected_direction}, author_id {expected_direction}"


@pytest.mark.parametrize(
    "sort,expected_operator",
    [("title_asc", ">"), ("title_desc", "<")],
)
def test_publications_cursor_title_modes(sort, expected_operator):
    clause = _publications_cursor(sort)
    assert "WHERE $cursorHasYear IS NULL" in clause
    assert "representativeYearGroup < toInteger($cursorHasYear)" in clause
    assert (
        f"OR (representativeYearGroup = toInteger($cursorHasYear)"
        f" AND publicationSortKey {expected_operator} $cursorKey)"
        in clause
    )
    assert f"AND representative.doi {expected_operator} $cursorDoi)" in clause
    assert "representativeSortYear" not in clause


@pytest.mark.parametrize(
    "sort,expected_operator",
    [("year_asc", ">"), ("year_desc", "<")],
)
def test_publications_cursor_year_modes(sort, expected_operator):
    clause = _publications_cursor(sort)
    assert "WHERE $cursorHasYear IS NULL" in clause
    assert "representativeYearGroup < toInteger($cursorHasYear)" in clause
    assert (
        f"OR (representativeYearGroup = toInteger($cursorHasYear) AND representativeSortYear {expected_operator} toInteger($cursorYear))"
        in clause
    )
    assert "AND publicationSortKey > $cursorKey" in clause
    assert "AND representative.doi > $cursorDoi)" in clause


@pytest.mark.parametrize(
    "sort,expected_direction",
    [("title_asc", "ASC"), ("title_desc", "DESC")],
)
def test_publications_order_title_modes(sort, expected_direction):
    order = _publications_order(sort)
    assert (
        order
        == (
            f"ORDER BY representativeYearGroup DESC,"
            f" publicationSortKey {expected_direction},"
            f" representative.doi {expected_direction}"
        )
    )


@pytest.mark.parametrize(
    "sort,expected_year_direction",
    [("year_asc", "ASC"), ("year_desc", "DESC")],
)
def test_publications_order_year_modes(sort, expected_year_direction):
    order = _publications_order(sort)
    assert (
        order
        == (
            f"ORDER BY representativeYearGroup DESC,"
            f" representativeSortYear {expected_year_direction},"
            " publicationSortKey ASC, representative.doi ASC"
        )
    )


@pytest.mark.parametrize(
    "query_builder,sort,expected_bits",
    [
        (
            person_collaborators_query,
            "name_asc",
            (
                "MATCH (rootPerson:RicgraphNode {value: $rootValue})"
                "-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})",
                "ORDER BY sortName ASC, author_id ASC",
                "OR sortName > $cursorName",
            ),
        ),
        (
            person_collaborators_query,
            "name_desc",
            (
                "ORDER BY sortName DESC, author_id DESC",
                "OR sortName < $cursorName",
            ),
        ),
        (
            org_members_query,
            "name_desc",
            (
                "MATCH (organization:RicgraphNode {value: $entityId})"
                "-[:LINKS_TO]-(personRoot:RicgraphNode {name: 'person-root'})",
                "ORDER BY sortName DESC, author_id DESC",
            ),
        ),
        (
            person_publications_query,
            "title_desc",
            (
                "MATCH (rootPerson:RicgraphNode {value: $rootValue})"
                "-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})",
                "ORDER BY representativeYearGroup DESC, publicationSortKey DESC, representative.doi DESC",
                "representativeYearGroup < toInteger($cursorHasYear)",
            ),
        ),
        (
            org_publications_query,
            "year_asc",
            (
                "MATCH (organization:RicgraphNode {value: $entityId})"
                "-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})",
                "ORDER BY representativeYearGroup DESC, representativeSortYear ASC,"
                " publicationSortKey ASC, representative.doi ASC",
                "OR (representativeYearGroup = toInteger($cursorHasYear) AND representativeSortYear > toInteger($cursorYear))",
            ),
        ),
        (
            person_organizations_query,
            "name_desc",
            (
                "MATCH (rootPerson:RicgraphNode {value: $rootValue})"
                "-[:LINKS_TO]-(organization:RicgraphNode {category: 'organization'})",
                "ORDER BY sortName DESC, organization_id DESC",
                "OR sortName < $cursorName",
            ),
        ),
        (
            org_related_orgs_query,
            "name_asc",
            (
                "MATCH (organization:RicgraphNode {value: $entityId})"
                "-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})",
                "ORDER BY sortName ASC, organization_id ASC",
                "OR sortName > $cursorName",
            ),
        ),
    ],
)
def test_query_builders_include_expected_sort_and_cursor_clauses(
    query_builder,
    sort,
    expected_bits,
):
    query = query_builder(sort)
    for bit in expected_bits:
        assert bit in query
    assert query.endswith("LIMIT $limit\n")
