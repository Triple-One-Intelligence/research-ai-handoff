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
    org_members_count_query,
    org_publications_query,
    org_publications_count_query,
    org_related_orgs_query,
    org_related_orgs_count_query,
    person_collaborators_query,
    person_collaborators_count_query,
    person_organizations_query,
    person_organizations_count_query,
    person_publications_query,
    person_publications_count_query,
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
                "MATCH (rootPerson:Person {id: $rootValue})-[coAuth:CO_AUTHORED]-(other:Person)",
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
        # Edge-driven collaborator sorts build a composite string key, so the keyset
        # cursor machinery (ascending order) is unchanged.
        (
            person_collaborators_query,
            "shared_desc",
            (
                "max(coalesce(coAuth.n_outputs, 0)) AS sharedOutputs",
                "toString(1000000 - sharedOutputs)",
                "ORDER BY sortName ASC, author_id ASC",
            ),
        ),
        (
            person_collaborators_query,
            "recent_desc",
            (
                "max(coalesce(coAuth.last_year, 0)) AS lastCollabYear",
                "toString(9999 - lastCollabYear)",
                "ORDER BY sortName ASC, author_id ASC",
            ),
        ),
        (
            org_members_query,
            "name_desc",
            (
                "MATCH (organization:Organization {id: $entityId})",
                "<-[:AFFILIATED_WITH]-(member:Person)",
                "ORDER BY sortName DESC, author_id DESC",
            ),
        ),
        (
            person_publications_query,
            "title_desc",
            (
                "MATCH (rootPerson:Person {id: $rootValue})-[:AUTHORED]->(publication:ResearchOutput)",
                "ORDER BY representativeYearGroup DESC, publicationSortKey DESC, representative.doi DESC",
                "representativeYearGroup < toInteger($cursorHasYear)",
            ),
        ),
        (
            org_publications_query,
            "year_asc",
            (
                "MATCH (organization:Organization {id: $entityId})",
                "-[:AUTHORED]->(publication:ResearchOutput)",
                "ORDER BY representativeYearGroup DESC, representativeSortYear ASC,"
                " publicationSortKey ASC, representative.doi ASC",
                "OR (representativeYearGroup = toInteger($cursorHasYear) AND representativeSortYear > toInteger($cursorYear))",
            ),
        ),
        (
            person_organizations_query,
            "name_desc",
            (
                "MATCH (rootPerson:Person {id: $rootValue})-[aff:AFFILIATED_WITH]->(organization:Organization)",
                "ORDER BY sortName DESC, organization_id DESC",
                "OR sortName < $cursorName",
            ),
        ),
        (
            org_related_orgs_query,
            "name_asc",
            (
                "MATCH (organization:Organization {id: $entityId})",
                "<-[:AFFILIATED_WITH]-(:Person)-[:AFFILIATED_WITH]->(rel:Organization)",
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


@pytest.mark.parametrize(
    "query_builder,expected_bits",
    [
        (
            person_collaborators_count_query,
            (
                "PEOPLE_NAME_RESOLUTION",
                "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
                "($internalFilter IS NULL OR is_internal = $internalFilter)",
                "WITH DISTINCT author_id LIMIT $countCap",
            ),
        ),
        (
            org_members_count_query,
            (
                "PEOPLE_NAME_RESOLUTION",
                "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
                "($internalFilter IS NULL OR is_internal = $internalFilter)",
                "WITH DISTINCT author_id LIMIT $countCap",
            ),
        ),
        (
            person_organizations_count_query,
            (
                "toLower(coalesce(organization.name, '')) AS sortName",
                "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
                "($internalFilter IS NULL OR is_internal = $internalFilter)",
                "WITH DISTINCT organization LIMIT $countCap",
            ),
        ),
        (
            org_related_orgs_count_query,
            (
                "toLower(coalesce(organization.name, '')) AS sortName",
                "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
                "($internalFilter IS NULL OR is_internal = $internalFilter)",
                "WITH DISTINCT organization LIMIT $countCap",
            ),
        ),
        (
            person_publications_count_query,
            (
                "trim(coalesce(publication.title, '')) AS normalizedTitle",
                "WHERE $titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter)",
                "WITH publication LIMIT $countCap",
            ),
        ),
        (
            org_publications_count_query,
            (
                "trim(coalesce(publication.title, '')) AS normalizedTitle",
                "WHERE $titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter)",
                "WITH publication LIMIT $countCap",
            ),
        ),
    ],
)
def test_count_queries_include_filter_contracts(query_builder, expected_bits):
    query = query_builder()
    for bit in expected_bits:
        if bit == "PEOPLE_NAME_RESOLUTION":
            assert "coalesce(personNode.display_name, personNode.name) AS rawName" in query
            assert "sortName" in query
        else:
            assert bit in query
