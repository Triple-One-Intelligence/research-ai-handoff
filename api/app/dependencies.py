# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Annotated

import httpx
from fastapi import Depends, Request

from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository

# This module is the single source of truth for FastAPI dependency type aliases.
# Centralising them here means construction changes (e.g. a new constructor argument)
# only need to be made in one place rather than in every file that uses the type.
#
# Note: AIServiceDep intentionally lives in services/pipeline_instrumentation.py rather than here.
# Moving it here would create a circular import:
#   dependencies.py → services/ai.py → dependencies.py (for HttpClientDep).


# Retrieves the shared AsyncClient stored on app.state for the lifetime of the application.
# All requests reuse this single client so the underlying TCP connection pool is shared,
# avoiding the overhead of a new TLS handshake per outbound request to the AI service.
def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]

# FastAPI calls Depends() with no arguments to instantiate the repository using its own
# __init__ signature, which in turn declares a DriverDep that FastAPI resolves to the
# module-level Neo4j driver singleton.
ConnectionsRepoDep = Annotated[ConnectionsRepository, Depends()]
PublicationsRepoDep = Annotated[PublicationsRepository, Depends()]
