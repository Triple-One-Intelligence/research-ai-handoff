# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import pytest

from app.utils.formatters import (
    _normalize_versions,
    authors_by_doi_from_author_root_rows,
    clean_name,
    clean_title,
    format_organizations,
    format_people,
    format_publications,
)
from app.utils.pagination import parse_year


def test_clean_name_handles_hash_comma_and_empty():
    assert clean_name("Doe, J.#uuid") == "Doe, J."
    assert clean_name(", Doe, J.") == "Doe, J."
    assert clean_name("   ") == ""
    assert clean_name(None) == ""


def test_authors_by_doi_deduplicates_names_per_doi():
    rows = [
        {"doi": "10.1/a", "author_id": "1", "rawName": "Alice A."},
        {"doi": "10.1/a", "author_id": "2", "rawName": "alice a."},
        {"doi": "10.1/b", "author_id": "3", "rawName": "Bob B.#x"},
    ]
    assert authors_by_doi_from_author_root_rows(rows) == {
        "10.1/a": ["Alice A."],
        "10.1/b": ["Bob B."],
    }


def test_clean_title_edge_cases():
    assert clean_title(None) is None
    assert clean_title(["A", "B"]) == "A"
    assert clean_title([]) is None
    assert clean_title("   ") is None
    assert clean_title(123) is None
    assert clean_title(["  A title  "]) == "A title"
    assert clean_title([123, "ignored"]) is None


def test_parse_year_branches():
    assert parse_year(2024) == 2024
    assert parse_year(" 2023 ") == 2023
    assert parse_year("invalid") is None
    assert parse_year(True) is None
    assert parse_year(False) is None
    assert parse_year(None) is None


def test_normalize_versions_non_list_returns_none():
    assert _normalize_versions(None) is None
    assert _normalize_versions("bad") is None


def test_normalize_versions_filters_and_parses_entries():
    versions = _normalize_versions(
        [
            {"doi": "10.1/a", "year": "2024", "category": "article"},
            {"doi": "10.1/b", "year": "unknown", "category": "preprint"},
            {"doi": "   ", "year": "2020", "category": "article"},
            {"year": "2021", "category": "missing-doi"},
            "skip-me",
        ]
    )
    assert versions == [
        {"doi": "10.1/a", "year": 2024, "category": "article"},
        {"doi": "10.1/b", "year": None, "category": "preprint"},
    ]


def test_format_people_preserves_sort_name_only_when_string():
    people = format_people(
        [
            {"author_id": "a1", "rawName": "Doe, J.", "sort_name": "doe,j"},
            {"author_id": "a2", "rawName": "Smith, A.", "sort_name": 123},
        ]
    )
    assert people[0].sort_name == "doe,j"
    assert people[1].sort_name is None


def test_format_people_missing_author_id_raises():
    with pytest.raises(KeyError):
        format_people([{"rawName": "No Id"}])


def test_format_organizations_missing_key_raises():
    with pytest.raises(KeyError):
        format_organizations([{"name": "Missing id"}])


def test_format_publications_versions_and_required_key():
    publications = format_publications(
        [
            {
                "doi": "10.1/a",
                "title": ["Publication title", "ignored"],
                "year": "2022",
                "category": "article",
                "versions": [{"doi": "10.1/a.v1", "year": "2021", "category": "preprint"}],
            }
        ]
    )
    assert publications[0].title == "Publication title"
    assert publications[0].year == 2022
    assert publications[0].versions == [{"doi": "10.1/a.v1", "year": 2021, "category": "preprint"}]

    with pytest.raises(KeyError):
        format_publications([{"title": "Missing DOI"}])
