# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
from contextlib import contextmanager
from enum import Enum
from typing import Annotated, get_args

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import PublicationsRepoDep
from app.exceptions import InvalidCursorError, InvalidEntityTypeError, InvalidSortError
from app.schemas.connections import (
    PUBLICATION_YEAR_QUERY_MAX,
    PUBLICATION_YEAR_QUERY_MIN,
    CollaboratorsResponse,
    Connections,
    ConnectionsCountsResponse,
    HighlightsResponse,
    MembersResponse,
    NameSort,
    OrganizationsResponse,
    PublicationsResponse,
    PublicationsSort,
)
from app.schemas.entities import PublicationDetails
from app.services.connections import ConnectionsService
from app.utils.pagination import extract_organization_cursor, extract_people_cursor, trim_page

log = logging.getLogger(__name__)
router = APIRouter(prefix="/connections")

# Enum query parameters give FastAPI enough information to validate values and reject
# unknown strings with a 422 before the handler body runs, eliminating the need for
# manual validation inside each route. They are derived from the Literal type definitions
# so the allowed values never drift out of sync with the service layer.
EntityTypeQuery = Enum("EntityTypeQuery", {"person": "person", "organization": "organization"}, type=str)
NameSortQuery = Enum("NameSortQuery", {v: v for v in get_args(NameSort)}, type=str)
PublicationsSortQuery = Enum("PublicationsSortQuery", {v: v for v in get_args(PublicationsSort)}, type=str)

ConnectionsServiceDep = Annotated[ConnectionsService, Depends()]


# Context manager used as a uniform error boundary for all connection routes.
# InvalidEntityTypeError, InvalidCursorError, and InvalidSortError are all client errors (400).
# Any other exception is an unexpected server error (500) and is logged with full traceback.
# Re-raising HTTPException ensures FastAPI's own error responses pass through unmodified.
@contextmanager
def _handle(entity_id: str):
    """Map service/repository exceptions to stable HTTP responses.

    Raises:
        HTTPException: 400 for known client errors and 500 for unexpected failures.
    """
    try:
        yield
    except (InvalidEntityTypeError, InvalidCursorError, InvalidSortError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        log.exception("Connections service error for entity_id=%r", entity_id)
        raise HTTPException(status_code=500, detail="Connections query failed.")


def _validate_year_bounds(year_from: int | None, year_to: int | None) -> None:
    """Validate inclusive year-range query bounds.

    Raises:
        HTTPException: If lower bound is greater than upper bound.
    """
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(
            status_code=400,
            detail="publication_year_from must be less than or equal to publication_year_to",
        )


# The /entity endpoint is the bulk loader — it returns all collections for a given entity
# in a single request, used on initial page load. Subsequent pagination uses the individual
# collection endpoints below.
@router.get("/entity", response_model=Connections)
async def get_entity_connections(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    max_publications: int = Query(50, ge=1, le=200),
    max_collaborators: int = Query(50, ge=1, le=200),
    max_organizations: int = Query(50, ge=1, le=200),
    max_members: int = Query(50, ge=1, le=200),
    sort_collaborators: NameSortQuery = Query(NameSortQuery.name_asc),
    sort_publications: PublicationsSortQuery = Query(PublicationsSortQuery.year_desc),
    sort_organizations: NameSortQuery = Query(NameSortQuery.name_asc),
    sort_members: NameSortQuery = Query(NameSortQuery.name_asc),
    publication_year_from: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
    publication_year_to: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
):
    """Return the combined connections payload used for initial entity-page load.

    Raises:
        HTTPException: 400 for invalid request values, 500 for backend/query failures.
    """
    _validate_year_bounds(publication_year_from, publication_year_to)
    with _handle(entity_id):
        # Request one extra item per collection. trim_page then cuts the list back to the
        # requested size, and extract_*_cursor uses the presence of the extra item as the
        # signal that another page exists — avoiding a separate COUNT query.
        result = await service.get_connections(
            entity_id=entity_id,
            entity_type=entity_type.value,
            max_publications=max_publications + 1,
            max_collaborators=max_collaborators + 1,
            max_organizations=max_organizations + 1,
            max_members=max_members + 1,
            collaborators_sort=sort_collaborators.value,
            publications_sort=sort_publications.value,
            organizations_sort=sort_organizations.value,
            members_sort=sort_members.value,
            publication_year_from=publication_year_from,
            publication_year_to=publication_year_to,
        )
    collaborators = result["collaborators"]
    publications = result["publications"]
    organizations = result["organizations"]
    members = result["members"]
    return Connections(
        entity_id=entity_id,
        entity_type=entity_type,
        collaborators=trim_page(collaborators, max_collaborators),
        publications=trim_page(publications, max_publications),
        organizations=trim_page(organizations, max_organizations),
        members=trim_page(members, max_members),
        collaborators_cursor=extract_people_cursor(collaborators, max_collaborators),
        publications_cursor=result["publications_cursor"],
        organizations_cursor=extract_organization_cursor(organizations, max_organizations),
        members_cursor=extract_people_cursor(members, max_members),
    )


@router.get("/counts", response_model=ConnectionsCountsResponse)
async def get_counts(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    publication_year_from: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
    publication_year_to: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
    people_name_filter: str | None = Query(None, max_length=200),
    publications_title_filter: str | None = Query(None, max_length=200),
    organizations_name_filter: str | None = Query(None, max_length=200),
):
    """Return capped section sizes for the right-panel CollapsibleCard badges.

    Each section's count is capped via cypher LIMIT $countCap so even huge
    organizations (Utrecht has ~50k members) short-circuit at the cap rather
    than enumerating fully.

    Raises:
        HTTPException: 400 for invalid year-range bounds, 500 for backend failures.
    """
    _validate_year_bounds(publication_year_from, publication_year_to)
    with _handle(entity_id):
        counts = await service.get_counts(
            entity_id=entity_id,
            entity_type=entity_type.value,
            publication_year_from=publication_year_from,
            publication_year_to=publication_year_to,
            people_name_filter=people_name_filter or None,
            publications_title_filter=publications_title_filter or None,
            organizations_name_filter=organizations_name_filter or None,
        )
    return ConnectionsCountsResponse(
        entity_id=entity_id,
        entity_type=entity_type,
        **counts,
    )


@router.get("/publication", response_model=PublicationDetails)
def get_publication_details(
    publications_repo: PublicationsRepoDep,
    doi: str = Query(..., min_length=1, max_length=500),
):
    """Return full details for a single publication: title, year, category, abstract, and authors.

    Raises:
        HTTPException: 404 if no DOI node is found, 500 on backend failures.
    """
    with _handle(doi):
        result = publications_repo.find_details_by_doi(doi)
    if result is None:
        raise HTTPException(status_code=404, detail="Publication not found.")
    return PublicationDetails(**result)


@router.get("/highlights", response_model=HighlightsResponse)
def get_highlights(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
):
    with _handle(entity_id):
        return service.get_highlights(entity_id, entity_type.value)


@router.get("/collaborators", response_model=CollaboratorsResponse)
def get_collaborators(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None),
    sort: NameSortQuery = Query(NameSortQuery.name_asc),
    name_filter: str | None = Query(None, max_length=200),
    # True = internal (UU) only, False = external only, omitted = both. Lets the
    # split right-panel groups page independently instead of slicing one
    # name-sorted page.
    internal: bool | None = Query(None),
):
    """Return a paginated collaborators list with a next-page cursor when available.

    Raises:
        HTTPException: 400 for invalid cursor/sort/entity values, 500 for backend failures.
    """
    with _handle(entity_id):
        collaborators = service.get_collaborators(
            entity_id=entity_id,
            entity_type=entity_type.value,
            max_collaborators=limit + 1,
            cursor=cursor,
            internal=internal,
            sort=sort.value,
            name_filter=name_filter or None,
        )
    return CollaboratorsResponse(
        entity_id=entity_id,
        entity_type=entity_type,
        collaborators=trim_page(collaborators, limit),
        cursor=extract_people_cursor(collaborators, limit),
    )


@router.get("/publications", response_model=PublicationsResponse)
def get_publications(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None),
    sort: PublicationsSortQuery = Query(PublicationsSortQuery.year_desc),
    publication_year_from: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
    publication_year_to: int | None = Query(None, ge=PUBLICATION_YEAR_QUERY_MIN, le=PUBLICATION_YEAR_QUERY_MAX),
    title_filter: str | None = Query(None, max_length=200),
):
    """Return paginated publications with optional year and title filtering.

    Raises:
        HTTPException: 400 for invalid bounds/cursor/sort/entity values, 500 on backend failures.
    """
    _validate_year_bounds(publication_year_from, publication_year_to)
    with _handle(entity_id):
        result = service.get_publications(
            entity_id=entity_id,
            entity_type=entity_type.value,
            fetch_limit=limit + 1,
            cursor=cursor,
            sort=sort.value,
            publication_year_from=publication_year_from,
            publication_year_to=publication_year_to,
            title_filter=title_filter or None,
        )
    return PublicationsResponse(
        entity_id=entity_id,
        entity_type=entity_type,
        publications=trim_page(result["publications"], limit),
        cursor=result["cursor"],
    )


@router.get("/organizations", response_model=OrganizationsResponse)
def get_organizations(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None),
    sort: NameSortQuery = Query(NameSortQuery.name_asc),
    name_filter: str | None = Query(None, max_length=200),
    internal: bool | None = Query(None),
):
    """Return paginated organization affiliations/relations and a continuation cursor.

    Raises:
        HTTPException: 400 for invalid cursor/sort/entity values, 500 for backend failures.
    """
    with _handle(entity_id):
        organizations = service.get_organizations(
            entity_id=entity_id,
            entity_type=entity_type.value,
            max_organizations=limit + 1,
            cursor=cursor,
            internal=internal,
            sort=sort.value,
            name_filter=name_filter or None,
        )
    return OrganizationsResponse(
        entity_id=entity_id,
        entity_type=entity_type,
        organizations=trim_page(organizations, limit),
        cursor=extract_organization_cursor(organizations, limit),
    )


@router.get("/members", response_model=MembersResponse)
def get_members(
    service: ConnectionsServiceDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None),
    sort: NameSortQuery = Query(NameSortQuery.name_asc),
    name_filter: str | None = Query(None, max_length=200),
):
    """Return paginated organization members and continuation cursor metadata.

    Raises:
        HTTPException: 400 for invalid cursor/sort/entity values, 500 for backend failures.
    """
    with _handle(entity_id):
        members = service.get_members(
            entity_id=entity_id,
            entity_type=entity_type.value,
            max_members=limit + 1,
            cursor=cursor,
            sort=sort.value,
            name_filter=name_filter or None,
        )
    return MembersResponse(
        entity_id=entity_id,
        entity_type=entity_type,
        members=trim_page(members, limit),
        cursor=extract_people_cursor(members, limit),
    )
