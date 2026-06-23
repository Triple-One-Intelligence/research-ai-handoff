# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import MagicMock, patch

import pytest

from app.exceptions import (
    InvalidEntityTypeError,
    InvalidSortError,
)
from app.schemas.connections import PUBLICATION_YEAR_DEDUP_FALLBACK
from app.services.connections import ConnectionsService, validate_entity_type


# Return a ConnectionsService with a mock repository.
def _service(rows=None):
    mock_repo = MagicMock()
    if rows is not None:
        for method in (
            "get_person_publications",
            "get_org_publications",
            "get_person_collaborators",
            "get_person_organizations",
            "get_org_related_orgs",
            "get_org_members",
        ):
            getattr(mock_repo, method).return_value = rows
    return ConnectionsService(repo=mock_repo), mock_repo


def test_validate_entity_type_accepts_person():
    validate_entity_type("person")  # no raise


def test_validate_entity_type_accepts_organization():
    validate_entity_type("organization")  # no raise


def test_validate_entity_type_rejects_invalid():
    with pytest.raises(InvalidEntityTypeError):
        validate_entity_type("team")


def test_get_collaborators_returns_empty_for_organization():
    service, _ = _service()
    assert service.get_collaborators("org-1", "organization", 10) == []


def test_get_collaborators_invalid_sort_raises():
    service, _ = _service()
    with pytest.raises(InvalidSortError):
        service.get_collaborators("p-1", "person", 10, sort="invalid")


@pytest.mark.parametrize("sort", ["name_asc", "name_desc"])
def test_get_collaborators_passes_sort_to_repo(sort):
    service, mock_repo = _service([{"author_id": "a-1", "rawName": "A Name"}])
    result = service.get_collaborators("p-1", "person", 5, sort=sort)
    assert len(result) == 1
    call_kwargs = mock_repo.get_person_collaborators.call_args.kwargs
    assert call_kwargs["sort"] == sort


@patch("app.services.connections.decode_cursor_pair")
def test_get_collaborators_decodes_cursor_and_maps_params(mock_decode):
    mock_decode.return_value = ("name,a", "a-1")
    service, mock_repo = _service([{"author_id": "a-1", "rawName": "A Name"}])

    result = service.get_collaborators("p-1", "person", 5, cursor="cur")
    assert len(result) == 1
    mock_decode.assert_called_once_with("cur", "name", "author_id")
    call_kwargs = mock_repo.get_person_collaborators.call_args.kwargs
    assert call_kwargs["limit"] == 5
    assert call_kwargs["cursor_name"] == "name,a"
    assert call_kwargs["cursor_author_id"] == "a-1"


def test_get_publications_invalid_sort_raises():
    service, _ = _service()
    with pytest.raises(InvalidSortError):
        service.get_publications("p-1", "person", 10, sort="invalid")


@patch("app.services.connections.extract_publication_cursor")
@patch("app.services.connections.decode_publication_cursor")
def test_get_publications_person_params(mock_decode, mock_extract):
    mock_decode.return_value = (None, None, "title:abc", "10.1/a")
    mock_extract.return_value = "next-cursor"
    service, mock_repo = _service([{"doi": "10.1/a"}])

    result = service.get_publications("p-1", "person", 3, cursor="cur")
    assert len(result["publications"]) == 1
    assert result["cursor"] == "next-cursor"
    call_kwargs = mock_repo.get_person_publications.call_args.kwargs
    assert call_kwargs["dedup_year_fallback"] == PUBLICATION_YEAR_DEDUP_FALLBACK
    assert call_kwargs["cursor_key"] == "title:abc"
    assert call_kwargs["cursor_doi"] == "10.1/a"


@pytest.mark.parametrize(
    "sort,expected_fallback",
    [("year_desc", -1), ("year_asc", 999999), ("title_asc", 999999), ("title_desc", 999999)],
)
@patch("app.services.connections.extract_publication_cursor")
@patch("app.services.connections.decode_publication_cursor")
def test_get_publications_year_fallback(mock_decode, mock_extract, sort, expected_fallback):
    mock_decode.return_value = (None, None, None, None)
    mock_extract.return_value = None
    service, mock_repo = _service([{"doi": "10.1/z"}])

    service.get_publications("o-1", "organization", 7, cursor=None, sort=sort)
    call_kwargs = mock_repo.get_org_publications.call_args.kwargs
    assert call_kwargs["year_fallback"] == expected_fallback
    assert call_kwargs["dedup_year_fallback"] == PUBLICATION_YEAR_DEDUP_FALLBACK


def test_get_organizations_invalid_sort_raises():
    service, _ = _service()
    with pytest.raises(InvalidSortError):
        service.get_organizations("o-1", "organization", 10, sort="invalid")


def test_get_members_invalid_sort_raises():
    service, _ = _service()
    with pytest.raises(InvalidSortError):
        service.get_members("o-1", "organization", 10, sort="invalid")


def test_get_members_returns_empty_for_person():
    service, _ = _service()
    assert service.get_members("person-1", "person", 10) == []


@pytest.mark.asyncio
async def test_get_connections_invalid_entity_type_raises():
    service, _ = _service()
    with pytest.raises(InvalidEntityTypeError):
        await service.get_connections("id", "invalid_type")


@pytest.mark.asyncio
async def test_get_connections_invalid_entity_type_message():
    service, _ = _service()
    with pytest.raises(InvalidEntityTypeError, match="must be 'person' or 'organization'"):
        await service.get_connections("id", "unknown_type")


@pytest.mark.asyncio
async def test_get_connections_person_returns_structure():
    service, _ = _service([])
    result = await service.get_connections("p1", "person")
    assert "collaborators" in result
    assert "publications" in result
    assert "organizations" in result
    assert "members" in result
    assert result["members"] == []


@pytest.mark.asyncio
async def test_get_connections_organization_returns_structure():
    service, _ = _service([])
    result = await service.get_connections("o1", "organization")
    assert "collaborators" in result
    assert "publications" in result
    assert "organizations" in result
    assert "members" in result
    assert result["collaborators"] == []


@pytest.mark.asyncio
async def test_get_connections_repo_exception_propagates():
    mock_repo = MagicMock()
    mock_repo.get_person_publications.side_effect = RuntimeError("driver not initialized")
    service = ConnectionsService(repo=mock_repo)
    with pytest.raises(RuntimeError, match="driver not initialized"):
        await service.get_connections("p1", "person")


@pytest.mark.asyncio
async def test_get_connections_person_invokes_all_three_repo_branches():
    # Confirms the asyncio.gather wires up the three concurrent sub-calls correctly.
    # If any branch is silently skipped the parallelisation win turns into a missing collection.
    service, repo = _service([])
    await service.get_connections("p1", "person")
    repo.get_person_publications.assert_called_once()
    repo.get_person_collaborators.assert_called_once()
    repo.get_person_organizations.assert_called_once()
    repo.get_org_members.assert_not_called()


@pytest.mark.asyncio
async def test_get_connections_organization_invokes_members_not_collaborators():
    service, repo = _service([])
    await service.get_connections("o1", "organization")
    repo.get_org_publications.assert_called_once()
    repo.get_org_related_orgs.assert_called_once()
    repo.get_org_members.assert_called_once()
    repo.get_person_collaborators.assert_not_called()
