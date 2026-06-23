# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
HTTP fetcher with cursor and offset pagination.

# Generic harvester HTTP layer with cursor-based pagination support.
"""

import logging
import os
import random
import threading
import time
from typing import Callable

import requests
import requests.adapters

from . import raw_store

log = logging.getLogger("harvest.fetcher")

TIMEOUT = 60
MAX_RETRIES = 5
RETRY_DELAY = 5  # base backoff (seconds); doubles each retry up to RETRY_DELAY_MAX
RETRY_DELAY_MAX = 60

# Callback signature: on_page(new_records_count, total_expected)
OnPage = Callable[[int, int], None]


class FetchError(Exception):
    """Raised when an HTTP fetch exhausts its retries.

    Lets callers distinguish a transport/rate-limit failure from a genuine
    empty result (no more pages). Without this, a rate-limited request looked
    identical to "end of data" and whole OpenAlex years were silently dropped.
    """


class _RateLimiter:
    """Thread-safe token-bucket limiter. ``acquire()`` blocks until a token
    is free, capping the *global* request rate across all caller threads.

    OpenAlex's polite pool allows ~10 req/s; bursting past it returns 429s
    which can escalate to a temporary IP-level throttle. A semaphore alone
    only bounds concurrency, not rate — three concurrent fast year-fetches
    can still exceed 10 req/s. This bucket bounds the rate directly so the
    harvest stays polite no matter how many threads page in parallel.
    """

    def __init__(self, rate: float, burst: float | None = None):
        self.rate = float(rate)
        self.capacity = float(burst) if burst is not None else float(rate)
        self.tokens = self.capacity
        self.timestamp = time.monotonic()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(
                    self.capacity,
                    self.tokens + (now - self.timestamp) * self.rate,
                )
                self.timestamp = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                wait = (1.0 - self.tokens) / self.rate
            time.sleep(wait)


# Shared limiter for every OpenAlex GET (year fetches, count probe, lineage).
# ~8 req/s stays comfortably under the ~10 req/s polite-pool ceiling even when
# several years page concurrently.
OPENALEX_RATE = 8.0
openalex_limiter = _RateLimiter(OPENALEX_RATE, burst=OPENALEX_RATE)

# Shared limiter for ORCID record fetches. The member API allows 24 req/s
# sustained and answers 403 (not 429) once you exceed it; a concurrency
# semaphore alone does not bound the rate, so enrichment runs tripped the
# penalty within minutes. Overridable via ORCID_RATE for slower recovery runs.
ORCID_RATE = float(os.environ.get("ORCID_RATE") or "12")
# Rate 0 disables pacing entirely (concurrency becomes the only knob, as the
# legacy crawler ran it) — a zero-rate bucket would never refill.
orcid_limiter = _RateLimiter(ORCID_RATE, burst=ORCID_RATE) if ORCID_RATE > 0 else None

# One shared keep-alive session for all GETs. Without it every request opened
# a fresh TLS connection; at enrichment volume that fingerprint made
# Cloudflare (fronting ORCID) reject the whole run with 403s. urllib3's pool
# is thread-safe, so harvester worker threads can share this freely.
_session = requests.Session()
_session.mount("https://", requests.adapters.HTTPAdapter(
    pool_connections=8, pool_maxsize=32))


def openalex_get(url: str, headers: dict | None = None,
                 params: dict | None = None) -> dict | list | None:
    """Single rate-limited, retried OpenAlex GET (count probe / lineage)."""
    return _get_with_retry(url, params=params, headers=headers,
                           limiter=openalex_limiter)


def fetch_openalex(url: str, headers: dict, chunksize: int = 150,
                   max_records: int = 0, on_page: OnPage | None = None) -> list:
    """Fetch from OpenAlex using cursor-based pagination."""
    params = {"cursor": "*", "per_page": str(chunksize)}
    all_records = []
    limit = max_records if max_records > 0 else 10_000_000

    while len(all_records) < limit:
        data = _get_with_retry(url, params=params, headers=headers,
                               limiter=openalex_limiter)
        if data is None:
            # Transport/rate-limit failure after all retries. Do NOT treat this
            # as end-of-data — that silently dropped entire rate-limited years.
            # Raise so the caller records a visible error (and can retry).
            raise FetchError(
                f"OpenAlex fetch failed after {MAX_RETRIES} retries "
                f"(cursor={params['cursor']}): {url}"
            )

        total = data.get("meta", {}).get("count", 0)
        results = data.get("results", [])
        if not results:
            break

        all_records.extend(results)
        if on_page:
            on_page(len(results), total)

        next_cursor = data.get("meta", {}).get("next_cursor")
        if next_cursor is None:
            break
        params["cursor"] = next_cursor

    return all_records


def fetch_pure(url: str, headers: dict, body: dict, chunksize: int = 500,
               max_records: int = 0, on_page: OnPage | None = None) -> list:
    """Fetch from Pure using offset-based pagination with POST."""
    params = {"size": chunksize, "offset": 0}
    all_records = []
    limit = max_records if max_records > 0 else 10_000_000

    while len(all_records) < limit:
        remaining = limit - len(all_records)
        if remaining < chunksize:
            params["size"] = remaining

        data = _post_with_retry(url, params=params, headers=headers, body=body)
        if data is None:
            # Retries exhausted. An empty endpoint returns {"count":0,"items":[]},
            # so None here is always a transport failure — NOT end-of-data.
            # Returning the partial `all_records` collected so far would
            # silently truncate the result (e.g. half a year's research
            # outputs). Raise so the caller records a visible error instead.
            raise FetchError(
                f"Pure fetch failed after {MAX_RETRIES} retries "
                f"(offset={params['offset']}): {url}"
            )

        total = data.get("count", 0)
        items = data.get("items", [])
        if not items:
            break

        all_records.extend(items)
        if on_page:
            on_page(len(items), total)

        params["offset"] = len(all_records)

    return all_records


def fetch_rsd(url: str, headers: dict = None) -> list:
    """Fetch from RSD in a single GET request."""
    data = _get_with_retry(url, headers=headers or {"Accept": "application/json"})
    if data is None:
        return []
    if isinstance(data, list):
        return data
    log.warning("RSD returned unexpected format: %s", type(data))
    return []


# Bounce-handling tuned on ORCID's Cloudflare edge (proven by the legacy
# orcid_enrich crawler): the edge rejects a large fraction of bulk requests
# with *instant* cheap 403/429/5xx regardless of pacing. Those are best
# retried fast with a small jitter — a long stall per bounce collapses
# throughput. Only an explicit Retry-After header means a genuine sustained
# limit; that one is honoured globally so every worker pauses together.
_GET_ATTEMPTS = 15
_throttle = {"until": 0.0}
_throttle_lock = threading.Lock()


def _get_with_retry(url: str, params: dict = None, headers: dict = None,
                    limiter: "_RateLimiter | None" = None) -> dict | list | None:
    cached = raw_store.http_get("GET", url, params)
    if cached is not raw_store.MISS:
        return cached
    delay = RETRY_DELAY
    bounces = 0
    for attempt in range(1, _GET_ATTEMPTS + 1):
        # Shared backoff: only set when a server sent a real Retry-After.
        wait = _throttle["until"] - time.monotonic()
        if wait > 0:
            time.sleep(min(wait, 30.0))
        if limiter is not None:
            limiter.acquire()
        try:
            resp = _session.get(url, params=params, headers=headers,
                                timeout=TIMEOUT)
        except Exception as exc:
            log.warning("GET attempt %d/%d failed: %s", attempt, _GET_ATTEMPTS, exc)
            if attempt < _GET_ATTEMPTS:
                time.sleep(delay)
                delay = min(delay * 2, RETRY_DELAY_MAX)
            continue
        # Definitive "no record" answers: cache the miss so reruns never
        # re-ask, and spend zero retries on it.
        if resp.status_code in (404, 409, 410):
            raw_store.http_put("GET", url, params, resp.status_code, None)
            return None
        if resp.status_code in (403, 429) or resp.status_code >= 500:
            bounces += 1
            ra = 0.0
            try:
                ra = float(resp.headers.get("Retry-After") or 0)
            except (TypeError, ValueError):
                ra = 0.0
            if ra > 0:
                with _throttle_lock:
                    _throttle["until"] = max(_throttle["until"],
                                             time.monotonic() + ra)
                time.sleep(min(ra, 30.0))
            else:
                time.sleep(random.uniform(0.2, 0.7))
            continue
        try:
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            log.warning("GET attempt %d/%d failed: %s", attempt, _GET_ATTEMPTS, exc)
            if attempt < _GET_ATTEMPTS:
                time.sleep(delay)
                delay = min(delay * 2, RETRY_DELAY_MAX)
            continue
        raw_store.http_put("GET", url, params, resp.status_code, data)
        return data
    log.error("All GET attempts failed for %s (bounces=%d)", url, bounces)
    return None


def _post_with_retry(url: str, params: dict = None, headers: dict = None,
                     body: dict = None) -> dict | None:
    cached = raw_store.http_get("POST", url, params, body)
    if cached is not raw_store.MISS:
        return cached
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(url, params=params, headers=headers,
                                 json=body, timeout=TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            raw_store.http_put("POST", url, params, resp.status_code, data, body)
            return data
        except Exception as exc:
            log.warning("POST attempt %d/%d failed: %s", attempt, MAX_RETRIES, exc)
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
    log.error("All POST attempts failed for %s", url)
    return None
