# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.repositories import driver
from app.routers import autocomplete, connections, entity, pipeline

logging.basicConfig(level=settings.LOGLEVEL, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)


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
