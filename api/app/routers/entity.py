# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
from enum import Enum

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from neo4j.exceptions import ServiceUnavailable

from app.repositories.driver import SessionDep
from app.repositories.queries import ORGANIZATION_LABEL_QUERY, PERSON_INFO_QUERY, PERSON_LABEL_QUERY
from app.schemas.entities import AffiliationPeriod, PersonInfo
from app.utils.formatters import clean_name

log = logging.getLogger(__name__)
router = APIRouter(prefix="/entity")

EntityTypeQuery = Enum("EntityTypeQuery", {"person": "person", "organization": "organization"}, type=str)


# Returns the display label for the given entity, or 404 if it does not exist in the graph.
@router.get("", response_class=PlainTextResponse)
def get_entity(
    session: SessionDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
):
    """Resolve and return the display label for a person or organization entity.

    Raises:
        HTTPException: With 404 when entity is not found; 503 when Neo4j is unavailable;
            or 500 on other lookup failures.
    """
    try:
        if entity_type == EntityTypeQuery.person:
            rows = session.run(PERSON_LABEL_QUERY, entityId=entity_id).data()
            if not rows:
                raise HTTPException(status_code=404, detail="Entity not found")
            return clean_name(rows[0].get("rawName"))
        # Organization branch: return the resolved display name (same `clean_name` path as people).
        rows = session.run(ORGANIZATION_LABEL_QUERY, entityId=entity_id).data()
        if not rows:
            raise HTTPException(status_code=404, detail="Entity not found")
        return clean_name(rows[0].get("name"))
    except HTTPException:
        raise
    except ServiceUnavailable:
        log.warning("Neo4j unavailable for entity_id=%r", entity_id)
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable.",
        )
    except Exception:
        log.exception("Entity lookup failed for entity_id=%r", entity_id)
        raise HTTPException(status_code=500, detail="Entity lookup failed.")


def _resolve_organization(is_uu: bool, external_organization: str | None) -> str | None:
    """Return the affiliation string for a non-UU person, or None.

    Returns None for UU persons (frontend shows the UU name via i18n),
    for persons not yet enriched, and for persons where enrichment found nothing.
    Only returns a value when OpenAlex enrichment produced a confirmed institution.
    """
    if is_uu:
        return None
    if external_organization:  # truthy non-empty string → confirmed by OpenAlex
        return external_organization
    return None


@router.get("/orginfo")
def get_org_info(
    session: SessionDep,
    entity_id: str = Query(...),
):
    """Return minimal organisation info: display name + internal (UU) flag.

    Drives the external-organisation notice and prompt gating in the frontend.

    Raises:
        HTTPException: 404 when the organisation is unknown, 500 on lookup failure.
    """
    try:
        rows = session.run(
            "MATCH (org:Organization {id: $entityId}) "
            "RETURN org.name AS name, coalesce(org.is_uu, false) AS is_uu LIMIT 1",
            entityId=entity_id,
        ).data()
        if not rows:
            raise HTTPException(status_code=404, detail="Entity not found")
        return {"name": rows[0].get("name"), "is_uu": bool(rows[0].get("is_uu"))}
    except HTTPException:
        raise
    except Exception:
        log.exception("Org info lookup failed for entity_id=%r", entity_id)
        raise HTTPException(status_code=500, detail="Entity info lookup failed.")


@router.get("/info", response_model=PersonInfo)
def get_person_info(
    session: SessionDep,
    entity_id: str = Query(...),
    entity_type: EntityTypeQuery = Query(...),
):
    """Return small profile info (departments, affiliation, ORCID) for a person.

    Raises:
        HTTPException: 422 for organization entity_type, 404 if the person is not in
            the graph, 500 for unexpected lookup failures.
    """
    if entity_type != EntityTypeQuery.person:
        raise HTTPException(status_code=422, detail="entity_type must be 'person' for /entity/info")
    try:
        label_rows = session.run(PERSON_LABEL_QUERY, entityId=entity_id).data()
        if not label_rows:
            raise HTTPException(status_code=404, detail="Entity not found")
        info_rows = session.run(PERSON_INFO_QUERY, entityId=entity_id).data()
        info = info_rows[0] if info_rows else {}
        is_uu = bool(info.get("is_uu"))
        organization = _resolve_organization(
            is_uu=is_uu,
            external_organization=info.get("external_organization"),
        )
        affiliations = [
            AffiliationPeriod(
                name=str(aff["name"]),
                # 'from' is a Python keyword, so the API field is start/end.
                start=aff.get("from"),
                end=aff.get("to"),
                current=bool(aff.get("current")),
                is_uu=bool(aff.get("is_uu")),
            )
            for aff in (info.get("affiliations") or [])
            if isinstance(aff, dict) and aff.get("name")
        ]
        return PersonInfo(
            author_id=entity_id,
            name=clean_name(label_rows[0].get("rawName")),
            departments=sorted(set(info.get("departments") or [])),
            is_uu=is_uu,
            organization=organization,
            orcid=(info.get("orcids") or [None])[0],
            openalex_id=(info.get("openalex_ids") or [None])[0],
            name_variant=info.get("name_variant"),
            n_outputs=info.get("n_outputs"),
            scopus_id=info.get("scopus_id"),
            isni=info.get("isni"),
            affiliations=affiliations,
        )
    except HTTPException:
        raise
    except Exception:
        log.exception("Entity info lookup failed for entity_id=%r", entity_id)
        raise HTTPException(status_code=500, detail="Entity info lookup failed.")
