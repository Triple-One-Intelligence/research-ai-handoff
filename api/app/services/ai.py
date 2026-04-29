# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict
from typing import TypedDict

import httpx
from fastapi.responses import StreamingResponse

from app.config import LLM_OPTS_HYDE, hyde_model, settings
from app.dependencies import HttpClientDep, PublicationsRepoDep
from app.exceptions import AIServiceConnectionError, AIServiceResponseError
from app.prompts import HYDE_CONTEXT_BLOCK_TEMPLATE, HYDE_PROMPT
from app.repositories.publications import VECTOR_SEARCH_MULTIPLIER
from app.schemas.ai import EntityRef, LLMPayload, LLMOptions
from app.services.interfaces import AbstractAIService
from app.utils.streaming import stream_llm_response

log = logging.getLogger(__name__)

# 220 tokens fits the 80-120 word target in HYDE_PROMPT with a small safety margin. HyDE
# output is only fed to the embedding model, so longer generations add latency without
# improving retrieval quality.
_HYDE_NUM_PREDICT = 220
# HyDE only needs the first few publication titles to land in the right vocabulary —
# adding more yields diminishing returns while increasing the HyDE prompt size.
_HYDE_CONTEXT_TITLE_LIMIT = 5


# Shared across all AIService instances: LRU-ish embed cache keyed by model + prompt text.
_embed_cache: OrderedDict[str, tuple[list[float], float]] = OrderedDict()
_embed_cache_lock = asyncio.Lock()


def _embed_cache_key(text: str) -> str:
    # Stable cache key for a prompt under the current embedding model.
    payload = f"{settings.EMBED_MODEL}\x00{text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _embed_cache_evict_expired_unlocked() -> None:
    # Drops expired entries; caller must hold _embed_cache_lock.
    now = time.monotonic()
    stale = [k for k, (_, exp) in _embed_cache.items() if exp <= now]
    for k in stale:
        del _embed_cache[k]


async def clear_embed_cache() -> None:
    # Clears the embedding cache (tests and admin/debug).
    async with _embed_cache_lock:
        _embed_cache.clear()


# Shared HyDE-output cache. Skips the HyDE LLM on repeat. Key covers every input that
# feeds the HyDE prompt so two callers with the same inputs always get the same abstract.
_hyde_cache: OrderedDict[str, tuple[str, float]] = OrderedDict()
_hyde_cache_lock = asyncio.Lock()


def _match_default_pipeline_prompt(prompt: str) -> str | None:
    """Return the base language code if `prompt` matches a default pipeline string.

    Returning the language (e.g. "en", "nl") instead of a bool lets the cache key include
    it, so the EN and NL versions of the same default prompt hash to different slots. HyDE
    output is then genuinely per-language — a Dutch user never receives an English
    abstract cached by an earlier EN click on the same person.
    """
    # Lazy to avoid loading prompts at module import.
    from app.prompts import _PIPELINE_PROMPTS  # noqa: PLC0415
    for lang_map in _PIPELINE_PROMPTS.values():
        for lang, text in lang_map.items():
            if prompt == text:
                return lang
    return None


def _hyde_cache_key(entity_id: str, entity_type: str, prompt: str, context_titles: list[str] | None) -> str:
    """Two-tier cache key for HyDE output.

    - Default per-pipeline prompts (from app.prompts) share an entity-scoped slot marked
      __default__:<lang>: one HyDE abstract per (entity, language) serves every default
      "summarise this person" call in that language. The language segment ensures EN and
      NL never share a cache slot, so a Dutch click never surfaces an English HyDE
      (and vice versa). Massive hit rate within a language.
    - Custom user prompts get a prompt-inclusive key so narrow queries ("papers about X")
      don't reuse the generic abstract. Hits only on exact repeat, which is still useful.

    HYDE_MODEL is resolved fresh so a model swap invalidates the cache. Titles are joined
    with NUL so different orderings/lengths produce different keys.
    """
    lang = _match_default_pipeline_prompt(prompt)
    prompt_slot = f"__default__:{lang}" if lang is not None else prompt
    titles_joined = "\x00".join(context_titles or [])
    payload = "\x00".join([hyde_model(), entity_type, entity_id, prompt_slot, titles_joined]).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _hyde_cache_evict_expired_unlocked() -> None:
    now = time.monotonic()
    stale = [k for k, (_, exp) in _hyde_cache.items() if exp <= now]
    for k in stale:
        del _hyde_cache[k]


async def clear_hyde_cache() -> None:
    async with _hyde_cache_lock:
        _hyde_cache.clear()


class SimilarPublication(TypedDict):
    doi: str
    title: str | None
    year: int | None
    category: str | None
    abstract: str | None
    score: float


# Constructs the payload sent to the Ollama /api/chat endpoint.
# num_ctx must be large enough to hold the full system prompt + context + reply;
# num_predict caps the reply length to avoid runaway generation.
# Extra per-pipeline sampling options (temperature, top_k, ...) can be merged via `extra_options`.
# `num_predict` overrides the default reply budget — used by the two-phase summary stream.
def build_llm_payload(
    system_prompt: str,
    user_prompt: str,
    num_predict: int | None = None,
    extra_options: dict | None = None,
) -> LLMPayload:
    """Construct the streamed chat payload expected by the Ollama chat API."""
    options: LLMOptions = {
        "num_predict": num_predict or settings.CHAT_MAX_TOKENS,
        "num_ctx": settings.CHAT_CONTEXT_WINDOW,
    }
    if extra_options:
        options.update(extra_options)  # type: ignore[typeddict-item]
    return {
        "model": settings.CHAT_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
        "options": options,
    }


class AIService(AbstractAIService):
    def __init__(self, publications: PublicationsRepoDep, http_client: HttpClientDep):
        self.publications = publications
        self.http_client = http_client

    async def _embed_fetch_uncached(self, text: str) -> list[float]:
        """Call Ollama /api/embed without using the in-memory cache.

        Raises:
            AIServiceConnectionError: If the AI service cannot be reached.
            AIServiceResponseError: If the AI service returns an error or empty embeddings.
        """
        result = await self._post(
            f"{settings.AI_SERVICE_URL}/api/embed",
            {"input": text, "model": settings.EMBED_MODEL, "options": {"num_gpu": settings.EMBED_NUM_GPU}},
        )
        embeddings = result.get("embeddings")
        if not embeddings or not embeddings[0]:
            raise AIServiceResponseError("AI service returned empty embeddings.")
        return embeddings[0]

    async def embed(self, text: str) -> list[float]:
        """Return an embedding vector, using the RAM cache when TTL and max entries allow.

        On every call we record `embed_cache_hit: True|False` into the debug sink so the
        DebugPanel can show a real signal instead of inferring "fast = cache".
        """
        # Lazy import to avoid circular load (services.pipeline imports from services.ai).
        from app.services.pipeline import record_debug  # noqa: PLC0415

        if settings.EMBED_CACHE_TTL_SECONDS <= 0:
            record_debug("embed_cache_hit", False)
            return await self._embed_fetch_uncached(text)

        key = _embed_cache_key(text)
        async with _embed_cache_lock:
            _embed_cache_evict_expired_unlocked()
            if key in _embed_cache:
                vec, exp = _embed_cache[key]
                if time.monotonic() < exp:
                    _embed_cache.move_to_end(key)
                    if settings.RAG_TIMING:
                        log.info("rag_timing phase=embed embed_cache_hit=1")
                    record_debug("embed_cache_hit", True)
                    return list(vec)
                del _embed_cache[key]

        vec = await self._embed_fetch_uncached(text)

        async with _embed_cache_lock:
            _embed_cache_evict_expired_unlocked()
            if key in _embed_cache:
                existing, exp = _embed_cache[key]
                if time.monotonic() < exp:
                    if settings.RAG_TIMING:
                        log.info("rag_timing phase=embed embed_cache_hit=1")
                    record_debug("embed_cache_hit", True)
                    return list(existing)
            while len(_embed_cache) >= settings.EMBED_CACHE_MAX_ENTRIES:
                _embed_cache.popitem(last=False)
            _embed_cache[key] = (vec, time.monotonic() + settings.EMBED_CACHE_TTL_SECONDS)
            _embed_cache.move_to_end(key)
        record_debug("embed_cache_hit", False)
        return list(vec)

    # Two-step retrieval: embed the prompt text, then use the vector to find the most
    # semantically similar publications in Neo4j. The entity scopes the search so only
    # publications linked to this person or organisation are returned.
    #
    # When `use_hyde` is True the embedded text is a hypothetical abstract generated by a
    # smaller LLM (HyDE), which materially improves recall on ambiguous queries.
    # Callers that already have a HyDE abstract (e.g. kicked off in parallel with graph
    # queries) can pass it as `hyde_text` to skip the LLM call here.
    #
    # When year_from/year_to are set, results outside the range are dropped in Python
    # (the vector index doesn't support range predicates). We over-fetch so the final
    # list still has up to top_k entries after filtering.
    async def get_similar_publications(
        self,
        prompt: str,
        entity: EntityRef,
        top_k: int,
        *,
        use_hyde: bool = False,
        hyde_text: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[SimilarPublication]:
        """Embed the prompt (or a HyDE abstract) and return vector-similar publications for the entity.

        Raises:
            AIServiceConnectionError: If embedding request cannot reach the AI service.
            AIServiceResponseError: If embedding response is invalid or non-successful.
            PublicationsError: If vector lookup in Neo4j fails.
        """
        if hyde_text is not None:
            text_to_embed = hyde_text or prompt
        elif use_hyde:
            text_to_embed = await self.generate_hypothetical_document(prompt, entity)
        else:
            text_to_embed = prompt

        t_embed0 = time.perf_counter()
        embedding = await self.embed(text_to_embed)
        embed_ms = (time.perf_counter() - t_embed0) * 1000.0

        # Over-fetch when a year filter is active so dropping out-of-range rows still leaves top_k.
        year_filter_active = year_from is not None or year_to is not None
        fetch_limit = top_k * VECTOR_SEARCH_MULTIPLIER if year_filter_active else top_k

        t_db0 = time.perf_counter()
        rows = await asyncio.to_thread(
            self.publications.find_similar_by_vector, embedding, entity, top_k, fetch_limit=fetch_limit
        )
        neo4j_ms = (time.perf_counter() - t_db0) * 1000.0

        if settings.RAG_TIMING:
            log.info(
                "rag_timing phase=get_similar_publications embed_ms=%.1f neo4j_ms=%.1f total_ms=%.1f "
                "rows=%d scope=%s top_k=%d searchK=%s",
                embed_ms,
                neo4j_ms,
                embed_ms + neo4j_ms,
                len(rows),
                entity.type,
                top_k,
                top_k * VECTOR_SEARCH_MULTIPLIER,
            )
        # Surface per-phase timings + the retrieval-gate counts in the DebugPanel. Imported
        # lazily to avoid the services.pipeline ↔ services.ai circular import at module load.
        from app.services.pipeline import record_timing, record_debug  # noqa: PLC0415
        record_timing("embed_ms", embed_ms)
        record_timing("vector_search_ms", neo4j_ms)
        record_debug("vector_raw_count", len(rows))

        def in_year_range(y) -> bool:
            if not year_filter_active:
                return True
            try:
                yi = int(y) if y is not None else None
            except (TypeError, ValueError):
                return False
            if yi is None:
                return False
            if year_from is not None and yi < year_from:
                return False
            if year_to is not None and yi > year_to:
                return False
            return True

        # Build per-row verdicts so the DebugPanel can show which rows the gate dropped
        # and why. Kept rows are capped at top_k after filtering; overflow rows are marked
        # dropped_cap to distinguish "filtered out" from "trimmed to top-k".
        kept_slots_remaining = top_k
        audit: list[dict] = []
        filtered: list[dict] = []
        for row in rows:
            score_ok = row["score"] >= settings.VECTOR_SIMILARITY_THRESHOLD
            year_ok = in_year_range(row["year"])
            if not score_ok:
                status = "dropped_score"
            elif not year_ok:
                status = "dropped_year"
            elif kept_slots_remaining <= 0:
                status = "dropped_cap"
            else:
                status = "kept"
                kept_slots_remaining -= 1
                filtered.append(row)
            audit.append({
                "doi": row.get("doi"),
                "title": row.get("title"),
                "year": row.get("year"),
                "score": row.get("score"),
                "status": status,
            })

        if rows:
            scores = [r["score"] for r in rows]
            log.debug(
                "vector search: %d raw, %d kept (score>=%.2f, years %s-%s)",
                len(rows), len(filtered), settings.VECTOR_SIMILARITY_THRESHOLD, year_from, year_to,
            )
            if scores:
                log.debug("vector search: score range %.3f–%.3f", min(scores), max(scores))
            record_debug("vector_score_stats", {
                "min": round(min(scores), 3),
                "mean": round(sum(scores) / len(scores), 3),
                "max": round(max(scores), 3),
            })
        record_debug("vector_kept_count", len(filtered))
        record_debug("vector_score_threshold", settings.VECTOR_SIMILARITY_THRESHOLD)
        record_debug("vector_audit", audit)
        return filtered  # type: ignore[return-value]

    # Generates a short hypothetical abstract whose embedding replaces the raw prompt
    # in vector search (HyDE pattern). `context_titles` — recent publication titles for
    # this entity — help the hypothetical land in the correct research vocabulary.
    #
    # Cached two-tier: default pipeline prompts share an entity-scoped slot (same HyDE
    # serves every "summarise this person" click); custom prompts get a prompt-inclusive
    # key (hits only on exact repeat). See _hyde_cache_key for the rationale.
    async def generate_hypothetical_document(
        self,
        prompt: str,
        entity: EntityRef,
        context_titles: list[str] | None = None,
    ) -> str:
        from app.services.pipeline import record_debug  # noqa: PLC0415

        cache_enabled = settings.HYDE_CACHE_TTL_SECONDS > 0
        cache_key = (
            _hyde_cache_key(entity.id, entity.type, prompt, context_titles)
            if cache_enabled else None
        )

        if cache_enabled and cache_key is not None:
            async with _hyde_cache_lock:
                _hyde_cache_evict_expired_unlocked()
                cached = _hyde_cache.get(cache_key)
                if cached is not None and time.monotonic() < cached[1]:
                    _hyde_cache.move_to_end(cache_key)
                    record_debug("hyde_cache_hit", True)
                    return cached[0]

        context_block = ""
        if context_titles:
            cleaned = [t.strip() for t in context_titles if t and t.strip()][:_HYDE_CONTEXT_TITLE_LIMIT]
            if cleaned:
                bullets = "\n".join(f"- {t}" for t in cleaned)
                context_block = HYDE_CONTEXT_BLOCK_TEMPLATE.format(entity_type=entity.type, titles=bullets)
        system = HYDE_PROMPT.format(
            entity_type=entity.type,
            entity_label=entity.label,
            context_block=context_block,
        )
        payload = {
            "model": hyde_model(),
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {**LLM_OPTS_HYDE, "num_predict": _HYDE_NUM_PREDICT},
        }
        try:
            result = await self._post(f"{settings.AI_SERVICE_URL}/api/chat", payload)
            content = result.get("message", {}).get("content", "")
            if content:
                log.debug("HyDE abstract (%d chars)", len(content))
                if cache_enabled and cache_key is not None:
                    # Only cache successful generations; prompt-fallbacks would otherwise
                    # poison the cache with the raw prompt.
                    async with _hyde_cache_lock:
                        _hyde_cache_evict_expired_unlocked()
                        while len(_hyde_cache) >= settings.HYDE_CACHE_MAX_ENTRIES:
                            _hyde_cache.popitem(last=False)
                        _hyde_cache[cache_key] = (content, time.monotonic() + settings.HYDE_CACHE_TTL_SECONDS)
                        _hyde_cache.move_to_end(cache_key)
                record_debug("hyde_cache_hit", False)
                return content
            log.debug("HyDE returned empty content, falling back to raw prompt")
            record_debug("hyde_cache_hit", False)
            return prompt
        except (AIServiceConnectionError, AIServiceResponseError):
            log.warning("HyDE generation failed, falling back to raw prompt")
            record_debug("hyde_cache_hit", False)
            return prompt

    # streaming_chat does not await anything — it returns a StreamingResponse immediately
    # and lets FastAPI drive the async generator inside it. `initial_event` is emitted
    # as a `debug` SSE frame before the token stream (used by the PIPELINE_DEBUG path).
    def streaming_chat(self, payload: LLMPayload, initial_event: dict | None = None) -> StreamingResponse:
        """Return a streaming chat response wrapper for FastAPI to consume."""
        return stream_llm_response(self.http_client, payload, initial_event=initial_event)

    async def _post(self, url: str, params: dict) -> dict:
        """Execute an AI-service POST request and normalize HTTP/client failures.

        Raises:
            AIServiceConnectionError: If the request fails before receiving a response.
            AIServiceResponseError: If the service responds with a non-2xx status.
        """
        try:
            resp = await self.http_client.post(url, json=params, timeout=60.0)
            resp.raise_for_status()
            return resp.json()
        except httpx.RequestError as exc:
            # RequestError covers DNS failures, connection refused, timeouts, etc.
            raise AIServiceConnectionError(f"Error connecting to AI service: {exc}") from exc
        except httpx.HTTPStatusError as exc:
            # HTTPStatusError means we got a response but with a 4xx/5xx status code.
            log.error("AI service error (status %d): %s", exc.response.status_code, exc.response.text)
            raise AIServiceResponseError("AI service returned an error.") from exc
