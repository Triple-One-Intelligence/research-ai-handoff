# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.repositories import driver
from app.routers import autocomplete, connections, entity, pipeline
from app.utils.security import BodySizeLimitMiddleware, RateLimitMiddleware

logging.basicConfig(level=settings.LOGLEVEL, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

# Budget for right-column (connections + autocomplete) endpoints in milliseconds.
# Breaches are logged as warnings so ops sees slow Neo4j paths without needing a
# dedicated metrics system. Tightening over time is the intent of the perf branch.
_RIGHT_COLUMN_BUDGET_MS = 5_000
# URL-path prefixes we want duration logging and budget warnings for. Pipeline calls
# are excluded because they stream and their latency is already instrumented via TFFT.
_RIGHT_COLUMN_PREFIXES = ("/connections", "/autocomplete", "/entity")


class RightColumnTimingMiddleware(BaseHTTPMiddleware):
    """Logs request duration for the endpoints the right column + search bar hit.

    Always emits a debug line so profiling is on-tap; promotes to a warning when the
    request exceeds ``_RIGHT_COLUMN_BUDGET_MS`` so SLO breaches land in production logs
    even without RAG_TIMING. Only the matching URL prefixes are timed — other routes
    (health, ready, pipelines) fall through untouched.
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        # FastAPI mounts the app at root_path="/api"; middleware sees the raw scope path,
        # which on the server becomes "/api/connections/…" but locally is "/connections/…".
        # Stripping "/api" here makes the prefix check robust across both environments.
        match_path = path[4:] if path.startswith("/api/") else path
        if not any(match_path.startswith(p) for p in _RIGHT_COLUMN_PREFIXES):
            return await call_next(request)

        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = (time.perf_counter() - t0) * 1000.0
        log.debug("%s %s duration_ms=%.1f", request.method, path, duration_ms)
        if settings.RAG_TIMING:
            log.info(
                "rag_timing phase=right_column route=%s method=%s duration_ms=%.1f status=%d",
                path, request.method, duration_ms, response.status_code,
            )
        if duration_ms > _RIGHT_COLUMN_BUDGET_MS:
            log.warning(
                "%s %s exceeded %dms budget: %.0fms",
                request.method, path, _RIGHT_COLUMN_BUDGET_MS, duration_ms,
            )
        return response


# lifespan manages resources that must exist for the entire process lifetime.
# Code before the yield runs on startup; code after runs on shutdown.
# The shared AsyncClient is stored on app.state so all requests reuse one connection pool
# instead of opening a new TCP connection per request to the AI service.
# driver.startup() connects to Neo4j with retry logic and ensures the fulltext index exists.
@asynccontextmanager
async def lifespan(app: FastAPI):
    driver.startup()
    async with httpx.AsyncClient() as http_client:
        app.state.http_client = http_client
        # One shared pipeline registry for production: repositories wrap the Neo4j driver
        # singleton and ``AIService`` is stateless aside from those references, so caching
        # avoids rebuilding every step graph on each ``POST /pipeline/...`` request.
        try:
            from app.pipelines.registry import build_registry
            from app.repositories.connections import ConnectionsRepository
            from app.repositories.driver import get_driver
            from app.repositories.publications import PublicationsRepository
            from app.services.ai import AIService

            neo_driver = get_driver()
            publications_repo = PublicationsRepository(neo_driver)
            connections_repo = ConnectionsRepository(neo_driver)
            app.state.pipeline_registry = build_registry(
                connections_repo,
                publications_repo,
                AIService(publications_repo, http_client),
            )
        except RuntimeError as exc:
            log.warning("Pipeline registry cache skipped: %s", exc)
            app.state.pipeline_registry = None
        yield
    driver.shutdown()


app = FastAPI(
    title="Research AI API",
    description="API",
    version="0.0.1",
    # root_path tells FastAPI that the app is mounted at /api behind a reverse proxy,
    # so generated URLs and the OpenAPI docs use the correct base path.
    root_path="/api",
    debug=settings.LOGLEVEL == "DEBUG",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",")],
    allow_credentials=True,
    # Restrict to the two methods and two headers actually used by the frontend.
    # A tighter allowlist reduces the attack surface for cross-origin requests.
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

# Registered after CORS so the timer captures the real handler duration and not the
# CORS preflight overhead. Only matches the right-column prefixes — see the class docstring.
app.add_middleware(RightColumnTimingMiddleware)

# Abuse protection: outermost so floods are refused before any routing or body
# parsing happens (Starlette middleware runs in reverse registration order).
app.add_middleware(RateLimitMiddleware)
app.add_middleware(BodySizeLimitMiddleware)

app.include_router(connections.router)
app.include_router(autocomplete.router)
app.include_router(entity.router)
app.include_router(pipeline.router)


# /health is a shallow liveness check — it returns 200 as long as the process is running,
# regardless of whether downstream dependencies are reachable. Used by load balancers
# to decide whether to send traffic to this instance.
@app.get("/health")
def health():
    return {"status": "ok", "service": "Research-AI API", "time": datetime.now().isoformat()}


# /ready is a deep readiness check — it probes both Neo4j and the AI service and returns 503
# if either is unavailable. Used by orchestrators (e.g. Kubernetes) to hold traffic until
# all dependencies are confirmed reachable after a deploy or restart.
@app.get("/ready")
async def ready(request: Request):
    try:
        # verify_connectivity() is blocking; run it in a thread to avoid stalling the event loop.
        await asyncio.wait_for(
            asyncio.to_thread(driver.get_driver().verify_connectivity),
            timeout=3.0,
        )
        neo4j_ok = True
    except Exception:
        neo4j_ok = False

    try:
        resp = await request.app.state.http_client.get(f"{settings.AI_SERVICE_URL}/api/tags", timeout=3.0)
        resp.raise_for_status()
        ai_ok = True
    except Exception:
        ai_ok = False

    overall_ok = neo4j_ok and ai_ok
    return JSONResponse(
        status_code=200 if overall_ok else 503,
        content={
            "status": "ok" if overall_ok else "degraded",
            "service": "Research-AI API",
            "time": datetime.now().isoformat(),
            "dependencies": {
                "neo4j": "ok" if neo4j_ok else "unavailable",
                "ai_service": "ok" if ai_ok else "unavailable",
            },
        },
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
