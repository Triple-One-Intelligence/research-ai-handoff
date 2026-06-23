# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Application-level abuse protection.

The API itself has no authentication; an internet-facing deployment is expected
to put auth at the reverse proxy (see docs/install-new-server.md). These
middlewares are the defence that ships *with* the code, so a deployment without
a hardened proxy still cannot have its GPU drained or its process flooded:

- per-client sliding-window rate limits, with a much tighter budget for the
  GPU-expensive ``/pipeline/*`` routes than for cheap reads;
- a request-body size cap (the API only ever receives small JSON bodies);
- a global cap on concurrently running pipeline streams (the GPU serves one
  request per model — queueing more than a few only builds a doomed backlog).

True DDoS absorption (thousands of source IPs, transport-level floods) cannot
be solved inside the application process; that layer belongs to the proxy/CDN.
This module keeps a single abuser or a small botnet from monopolising the GPU
and keeps flood damage bounded.
"""

import ipaddress
import logging
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

log = logging.getLogger(__name__)

# Liveness probes must never be throttled — load balancers interpret failures
# as "instance down".
_EXEMPT_PATHS = ("/health", "/ready")


def _is_public(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_global
    except ValueError:
        return False


def client_ip(request: Request) -> str:
    """Best-effort client identity behind the nginx → caddy proxy chain.

    The X-Forwarded-For chain is scanned right to left and the first public IP
    wins: rightmost entries were appended by our own proxies, while anything an
    attacker injects sits further left — so spoofed values can never claim a
    fresh budget. With no public hop (local testing), fall back to the
    rightmost entry / direct peer, collapsing local traffic into one bucket.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        for hop in reversed(hops):
            if _is_public(hop):
                return hop
        if hops:
            return hops[-1]
    return request.client.host if request.client else "unknown"


def _is_pipeline(path: str) -> bool:
    # The app is mounted at /api behind the proxy; locally the prefix is absent.
    return "/pipeline/" in path


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client sliding-window limits: cheap routes get a generous budget,
    ``/pipeline/*`` a tight one. Set either limit to 0 to disable that bucket.

    State is in-process (one uvicorn worker serves the app); a restart resets
    the windows, which is acceptable for abuse protection.
    """

    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._last_prune = time.monotonic()

    def _allow(self, key: tuple[str, str], limit: int) -> bool:
        now = time.monotonic()
        window = self._hits[key]
        cutoff = now - 60.0
        while window and window[0] < cutoff:
            window.popleft()
        if len(window) >= limit:
            return False
        window.append(now)
        # Drop idle clients every few minutes so the map cannot grow unbounded.
        if now - self._last_prune > 300:
            self._last_prune = now
            for k in [k for k, w in self._hits.items() if not w or w[-1] < cutoff]:
                del self._hits[k]
        return True

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.endswith(_EXEMPT_PATHS):
            return await call_next(request)

        pipeline = _is_pipeline(path)
        limit = (
            settings.RATE_LIMIT_PIPELINE_PER_MINUTE
            if pipeline
            else settings.RATE_LIMIT_GENERAL_PER_MINUTE
        )
        if limit > 0:
            ip = client_ip(request)
            if not self._allow((ip, "pipeline" if pipeline else "general"), limit):
                log.warning("rate limit hit: ip=%s path=%s", ip, path)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests; please slow down."},
                    headers={"Retry-After": "30"},
                )
        return await call_next(request)


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized request bodies up front. Every legitimate request body
    in this API is a small JSON document; anything bigger is a flood attempt or
    a bug, and parsing it would burn CPU/memory for nothing."""

    async def dispatch(self, request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.MAX_REQUEST_BODY_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Request body too large."})
        return await call_next(request)


class PipelineSlots:
    """Global cap on concurrently running pipeline streams.

    The GPU runs one request per model (OLLAMA_NUM_PARALLEL=1); a queue deeper
    than a few entries means every new caller waits minutes for a stream that
    will likely be abandoned. Refusing early with 429 keeps the GPU available
    for real users and gives honest feedback.
    """

    def __init__(self):
        self.active = 0

    def acquire(self) -> None:
        limit = settings.PIPELINE_MAX_CONCURRENT
        if limit > 0 and self.active >= limit:
            raise HTTPException(
                status_code=429,
                detail="The AI service is at capacity; please retry in a moment.",
                headers={"Retry-After": "15"},
            )
        self.active += 1

    def release(self) -> None:
        self.active = max(0, self.active - 1)


pipeline_slots = PipelineSlots()
