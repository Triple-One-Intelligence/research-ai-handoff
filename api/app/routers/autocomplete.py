# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from neo4j.exceptions import ServiceUnavailable

from app.exceptions import AutocompleteError, InvalidQueryError
from app.schemas.entities import Suggestions
from app.services.autocomplete import AutocompleteService

log = logging.getLogger(__name__)
router = APIRouter(prefix="/autocomplete")

AutocompleteServiceDep = Annotated[AutocompleteService, Depends()]


@router.get("", response_model=Suggestions)
def suggest(
    service: AutocompleteServiceDep,
    query: str = Query(...),
    limit: int = Query(10, ge=1, le=100),
):
    """Return autocomplete suggestions mapped to HTTP-level error semantics.

    Raises:
        HTTPException: With 400, 503, or 500 depending on validation and backend failures.
    """
    try:
        return service.get_suggestions(query, limit)
    except InvalidQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ServiceUnavailable:
        log.warning("Autocomplete service unavailable for query=%r", query)
        raise HTTPException(status_code=503, detail="Autocomplete service unavailable.")
    except AutocompleteError:
        log.exception("Autocomplete service error for query=%r", query)
        raise HTTPException(status_code=500, detail="Autocomplete query failed.")
    except RuntimeError:
        log.error("Autocomplete backend not initialized for query=%r", query)
        raise HTTPException(status_code=503, detail="Autocomplete backend not initialized.")
    except Exception:
        log.exception("Unexpected error while handling autocomplete for query=%r", query)
        raise HTTPException(status_code=500, detail="Autocomplete query failed.")
