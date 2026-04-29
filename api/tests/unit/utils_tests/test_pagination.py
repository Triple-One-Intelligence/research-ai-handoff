# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import patch

import pytest

from app.exceptions import InvalidCursorError
from app.schemas.entities import Organization, Person
from app.utils.pagination import (
    decode_cursor,
    decode_cursor_pair,
    decode_publication_cursor,
    encode_cursor,
    extract_organization_cursor,
    extract_people_cursor,
    extract_publication_cursor,
    trim_page,
)


def test_encode_decode_cursor_roundtrip():
    payload = {"name": "alpha", "author_id": "a-1"}
    cursor = encode_cursor(payload)
    assert decode_cursor(cursor, ("name", "author_id")) == payload


@pytest.mark.parametrize("cursor", ["%%%not-base64%%%", encode_cursor(["bad", "payload"])])
def test_decode_cursor_invalid_payload_raises(cursor):
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, ("name",))


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "", "author_id": "a-1"},
        {"name": "alpha", "author_id": ""},
        {"name": 42, "author_id": "a-1"},
    ],
)
def test_decode_cursor_required_keys_validation(payload):
    with pytest.raises(InvalidCursorError):
        decode_cursor(encode_cursor(payload), ("name", "author_id"))


def test_decode_cursor_none_returns_empty():
    assert decode_cursor(None, ("name",)) == {}


def test_decode_cursor_pair_no_cursor_returns_none_pair():
    assert decode_cursor_pair(None, "name", "author_id") == (None, None)


def test_decode_cursor_pair_returns_values():
    cursor = encode_cursor({"sort_key": "title:abc", "doi": "10.1/a"})
    assert decode_cursor_pair(cursor, "sort_key", "doi") == ("title:abc", "10.1/a")


def test_decode_cursor_pair_invalid_cursor_raises():
    with pytest.raises(InvalidCursorError):
        decode_cursor_pair("not-valid", "name", "author_id")


def test_extract_people_cursor_no_extra_item_returns_none():
    people = [Person(author_id="a1", name="One", sort_name="one")]
    assert extract_people_cursor(people, 1) is None


def test_extract_people_cursor_limit_zero_returns_none():
    people = [Person(author_id="a1", name="One", sort_name="one")]
    assert extract_people_cursor(people, 0) is None


def test_extract_people_cursor_empty_author_id_returns_none():
    people = [
        Person(author_id="", name="One", sort_name="one"),
        Person(author_id="a2", name="Two", sort_name="two"),
    ]
    assert extract_people_cursor(people, 1) is None


def test_extract_people_cursor_uses_fallback_name():
    people = [
        Person(author_id="a1", name="Name One"),
        Person(author_id="a2", name="Name Two"),
    ]
    cursor = extract_people_cursor(people, 1)
    assert decode_cursor(cursor, ("name", "author_id")) == {"name": "Name One", "author_id": "a1"}


def test_extract_people_cursor():
    people = [
        Person(author_id="a1", name="A One", sort_name="one,a"),
        Person(author_id="a2", name="A Two", sort_name="two,a"),
    ]
    cursor = extract_people_cursor(people, 1)
    assert decode_cursor(cursor, ("name", "author_id")) == {"name": "one,a", "author_id": "a1"}


def test_extract_organization_cursor():
    organizations = [
        Organization(organization_id="o1", name="Org One"),
        Organization(organization_id="o2", name="Org Two"),
    ]
    cursor = extract_organization_cursor(organizations, 1)
    assert decode_cursor(cursor, ("name", "organization_id")) == {
        "name": "org one",
        "organization_id": "o1",
    }


def test_extract_publication_cursor():
    rows = [
        {"doi": "10.1/a", "title": "Alpha Title", "sort_key": "title:alpha title", "year_group": 1},
        {"doi": "10.1/b", "title": "Beta Title", "sort_key": "title:beta title", "year_group": 1},
    ]
    cursor = extract_publication_cursor(rows, 1, sort="title_asc")
    assert decode_cursor(cursor, ("sort_has_year", "sort_key", "doi")) == {
        "sort_has_year": "1",
        "sort_key": "title:alpha title",
        "doi": "10.1/a",
    }


def test_extract_publication_cursor_returns_none_without_sort_key():
    rows = [
        {"doi": "10.1/a", "title": "Alpha"},
        {"doi": "10.1/b", "title": "Beta", "sort_key": "title:beta"},
    ]
    assert extract_publication_cursor(rows, 1, sort="title_asc") is None


def test_extract_publication_cursor_returns_none_without_year_group():
    rows = [
        {"doi": "10.1/a", "title": "Alpha", "sort_key": "title:alpha"},
        {"doi": "10.1/b", "title": "Beta", "sort_key": "title:beta", "year_group": 1},
    ]
    assert extract_publication_cursor(rows, 1, sort="title_asc") is None


def test_extract_publication_cursor_uses_row_sort_key():
    rows = [
        {"doi": "10.1/a", "title": "Wrong Title", "sort_key": "title:canonical-from-cypher", "year_group": 1},
        {"doi": "10.1/b", "title": "Beta", "sort_key": "title:beta", "year_group": 1},
    ]
    cursor = extract_publication_cursor(rows, 1, sort="title_asc")
    assert decode_cursor(cursor, ("sort_has_year", "sort_key", "doi")) == {
        "sort_has_year": "1",
        "sort_key": "title:canonical-from-cypher",
        "doi": "10.1/a",
    }


def test_extract_publication_cursor_uses_doi_sort_key_for_empty_title():
    rows = [
        {"doi": "10.1/a", "title": None, "sort_key": "doi:10.1/a", "year_group": 1},
        {"doi": "10.1/b", "title": "Has Title", "sort_key": "title:has title", "year_group": 1},
    ]
    cursor = extract_publication_cursor(rows, 1, sort="title_asc")
    assert decode_cursor(cursor, ("sort_has_year", "sort_key", "doi")) == {
        "sort_has_year": "1",
        "sort_key": "doi:10.1/a",
        "doi": "10.1/a",
    }


def test_extract_publication_cursor_year_desc_includes_sort_year():
    rows = [
        {"doi": "10.1/a", "title": "Alpha", "year": 2024, "sort_key": "title:alpha", "year_group": 1},
        {"doi": "10.1/b", "title": "Beta", "year": 2023, "sort_key": "title:beta", "year_group": 1},
    ]
    cursor = extract_publication_cursor(rows, 1, sort="year_desc")
    assert decode_cursor(cursor, ("sort_has_year", "sort_year", "sort_key", "doi")) == {
        "sort_has_year": "1",
        "sort_year": "2024",
        "sort_key": "title:alpha",
        "doi": "10.1/a",
    }


def test_decode_publication_cursor_by_sort_mode():
    title_cursor = encode_cursor({"sort_has_year": "1", "sort_key": "title:a", "doi": "10.1/a"})
    year_cursor = encode_cursor({"sort_has_year": "1", "sort_year": "2022", "sort_key": "title:b", "doi": "10.1/b"})
    assert decode_publication_cursor(title_cursor, "title_asc") == ("1", None, "title:a", "10.1/a")
    assert decode_publication_cursor(year_cursor, "year_asc") == ("1", "2022", "title:b", "10.1/b")


def test_decode_publication_cursor_year_mode_missing_sort_year_raises():
    invalid_year_cursor = encode_cursor({"sort_key": "title:a", "doi": "10.1/a"})
    with pytest.raises(InvalidCursorError):
        decode_publication_cursor(invalid_year_cursor, "year_desc")


def test_decode_publication_cursor_title_mode_missing_sort_key_raises():
    invalid_title_cursor = encode_cursor({"doi": "10.1/a"})
    with pytest.raises(InvalidCursorError):
        decode_publication_cursor(invalid_title_cursor, "title_desc")


@pytest.mark.parametrize(
    "sort,expected_sort_year",
    [
        ("year_desc", "-1"),
        ("year_asc", "999999"),
    ],
)
@patch("app.utils.pagination.parse_year", return_value=None)
def test_extract_publication_cursor_uses_year_fallback_when_parse_year_returns_none(
    _mock_parse_year,
    sort,
    expected_sort_year,
):
    rows = [
        {"doi": "10.1/a", "title": "Alpha", "year": 2024, "sort_key": "title:alpha", "year_group": 1},
        {"doi": "10.1/b", "title": "Beta", "year": 2023, "sort_key": "title:beta", "year_group": 1},
    ]
    cursor = extract_publication_cursor(rows, 1, sort=sort)
    assert decode_cursor(cursor, ("sort_has_year", "sort_year", "sort_key", "doi")) == {
        "sort_has_year": "1",
        "sort_year": expected_sort_year,
        "sort_key": "title:alpha",
        "doi": "10.1/a",
    }


def test_extract_organization_cursor_blank_name_returns_none():
    organizations = [
        Organization(organization_id="o1", name=""),
        Organization(organization_id="o2", name="Org Two"),
    ]
    assert extract_organization_cursor(organizations, 1) is None


def test_extract_people_cursor_blank_name_and_fallback_returns_none():
    people = [
        Person(author_id="a1", name="   ", sort_name=""),
        Person(author_id="a2", name="Two", sort_name="two"),
    ]
    assert extract_people_cursor(people, 1) is None


def test_trim_page_behaviors():
    assert trim_page([1, 2, 3], 2) == [1, 2]
    assert trim_page([1, 2, 3], 0) == []
    assert trim_page([1, 2, 3], -1) == []
