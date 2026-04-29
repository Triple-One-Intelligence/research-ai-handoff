# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
from enum import Enum

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse

from app.repositories.driver import SessionDep
from app.repositories.queries import ORGANIZATION_LABEL_QUERY, PERSON_LABEL_QUERY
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
        HTTPException: With 404 when entity is not found, or 500 on lookup failures.
    """
    try:
        if entity_type == EntityTypeQuery.person:
            rows = session.run(PERSON_LABEL_QUERY, entityId=entity_id).data()
            if not rows:
                raise HTTPException(status_code=404, detail="Entity not found")
            return clean_name(rows[0].get("rawName"))
        rows = session.run(ORGANIZATION_LABEL_QUERY, entityId=entity_id).data()
        if not rows:
            raise HTTPException(status_code=404, detail="Entity not found")
        return rows[0]["name"]
    except HTTPException:
        raise
    except Exception:
        log.exception("Entity lookup failed for entity_id=%r", entity_id)
        raise HTTPException(status_code=500, detail="Entity lookup failed.")
