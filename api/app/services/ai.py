# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
import hashlib
import logging
import re
import time
from collections import OrderedDict
from typing import Literal, TypedDict

import httpx
from fastapi.responses import StreamingResponse

from app.config import LLM_OPTS_HYDE, hyde_model, settings
from app.pipelines.constants import HYDE_CONTEXT_TITLE_SEED, SUMMARY_HYDE_CONTEXT_PUB_SEED
from app.dependencies import HttpClientDep, PublicationsRepoDep
from app.exceptions import AIServiceConnectionError, AIServiceResponseError
from app.prompts import (
    HYDE_CONTEXT_BLOCK_TEMPLATE,
    HYDE_CONTEXT_PUBLICATIONS_BLOCK_TEMPLATE,
    HYDE_PROMPT,
    HYDE_PROMPT_TOPIC_KEYWORD,
)
from app.repositories.publications import VECTOR_SEARCH_MULTIPLIER
from app.schemas.ai import EntityRef, LLMOptions, LLMPayload
from app.services.interfaces import AbstractAIService
from app.utils.streaming import stream_llm_response

log = logging.getLogger(__name__)

# Hybrid retrieval: queries longer than this are treated as prose (HyDE territory),
# not as Lucene keyword queries — the lexical leg is skipped.
HYBRID_QUERY_MAX_CHARS = 200

# Standard Reciprocal Rank Fusion constant; dampens the head so one leg's #1 cannot
# drown out broad agreement between the legs.
RRF_K = 60


def _rrf_fuse(vector_rows: list[dict], fulltext_rows: list[dict]) -> list[dict]:
    """Fuse vector and lexical result lists by Reciprocal Rank Fusion.

    Rows are merged by DOI. Vector rows keep their cosine ``score`` (the similarity
    gate still applies); fulltext-only rows carry ``score=None`` plus the Lucene
    score under ``lexical_score`` — the two scales are not comparable, which is why
    fusion uses ranks. ``match_type`` records which leg(s) found each row.
    """
    fused: dict[str, dict] = {}
    rrf: dict[str, float] = {}
    for rank, row in enumerate(vector_rows):
        key = row["doi"]
        fused[key] = {**row, "match_type": "vector"}
        rrf[key] = rrf.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, row in enumerate(fulltext_rows):
        key = row["doi"]
        if key in fused:
            fused[key]["match_type"] = "both"
        else:
            fused[key] = {**row, "score": None, "lexical_score": row["score"], "match_type": "fulltext"}
        rrf[key] = rrf.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
    return sorted(fused.values(), key=lambda r: rrf[r["doi"]], reverse=True)

# 220 tokens fits the 80-120 word target in HYDE_PROMPT with a small safety margin. HyDE
# output is only fed to the embedding model, so longer generations add latency without
# improving retrieval quality.
_HYDE_NUM_PREDICT = 220
# HyDE only needs the first few publication titles to land in the right vocabulary —
# adding more yields diminishing returns while increasing the HyDE prompt size.
_HYDE_CONTEXT_TITLE_LIMIT = HYDE_CONTEXT_TITLE_SEED
_HYDE_CONTEXT_PUBLICATION_LIMIT = SUMMARY_HYDE_CONTEXT_PUB_SEED

# Extra num_predict budget granted on top of CHAT_MAX_TOKENS when thinking is enabled, so the
# answer still has room after the chain-of-thought. The context window itself stays unified
# (settings.CHAT_CONTEXT_WINDOW, raised to 16384) so prompt + reasoning + answer all fit without
# forcing a separate, reload-inducing num_ctx for thinking requests.
_THINKING_TOKEN_HEADROOM = 6144

# Reasoning ("thinking") models such as Qwen3 wrap their chain-of-thought in <think>...</think>
# before the real answer. For HyDE we only want the hypothetical abstract: the reasoning text
# must never reach the embedder or it pollutes the vector query. We disable thinking in the
# payload (think=False) AND strip any residual tags here, so HyDE is robust to whichever model
# HYDE_MODEL points at. Matches an unclosed <think> too (model hit the token cap mid-thought).
_THINK_BLOCK_RE = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL | re.IGNORECASE)


# Fallback when Ollama /api/show is unreachable: model families known to emit
# chain-of-thought via the `think` option. The authoritative source is the
# `capabilities` array from /api/show (checked per model in list_models).
_THINKING_MODEL_FAMILIES = ("qwen3", "deepseek-r1", "qwq", "magistral", "smallthinker", "gemma4")


def supports_thinking(model_name: str) -> bool:
    """Family-heuristic fallback for the Ollama `think` capability."""
    name = (model_name or "").lower()
    return any(name.startswith(family) for family in _THINKING_MODEL_FAMILIES)


def _strip_reasoning(text: str) -> str:
    """Remove <think>…</think> reasoning blocks from a model reply, leaving only the answer."""
    return _THINK_BLOCK_RE.sub("", text).strip()


def _model_generation(model_name: str) -> str | None:
    """Picker badge for known model lineages: gemma4 is the current ("new") product
    model, command-r the previous ("old") one kept around for side-by-side comparison.
    Unknown models get no badge."""
    name = (model_name or "").lower()
    if name.startswith("gemma4"):
        return "new"
    if name.startswith("command-r"):
        return "old"
    return None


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



def _hyde_cache_key(
    entity_id: str,
    entity_type: str,
    language: str,
    context_titles: list[str] | None,
    *,
    cache_segment: str | None = None,
    context_publication_blocks: list[str] | None = None,
) -> str:
    """Two-tier cache key for HyDE output.

    - Default per-pipeline prompts (from app.prompts) share an entity-scoped slot marked
      __default__:<lang>: one HyDE abstract per (entity, language) serves every default
      "summarise this person" call in that language. The language segment ensures EN and
      NL never share a cache slot, so a Dutch click never surfaces an English HyDE
      (and vice versa). Massive hit rate within a language.
    - Topic-keyword and other non-default prompts pass ``cache_segment`` so each distinct
      user query (and HyDE template) maps to its own slot.

    HYDE_MODEL is resolved fresh so a model swap invalidates the cache. Titles are joined
    with NUL so different orderings/lengths produce different keys.
    """
    prompt_slot = cache_segment if cache_segment is not None else f"__default__:{language}"
    if context_publication_blocks:
        material = "\x00".join(context_publication_blocks)
        kind = "pub_blocks"
    else:
        material = "\x00".join(context_titles or [])
        kind = "titles"
    payload = "\x00".join([hyde_model(), entity_type, entity_id, prompt_slot, kind, material]).encode("utf-8")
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
    model: str | None = None,
    think: bool = False,
) -> LLMPayload:
    """Construct the streamed chat payload expected by the Ollama chat API.

    ``model`` overrides the per-request chat model; when omitted the server default
    (``settings.CHAT_MODEL``) is used. ``think`` enables reasoning models' chain-of-thought
    (streamed separately in ``message.thinking``); default False for fast grounded answers.
    """
    # Reasoning is generated before the answer and shares num_predict, so when thinking is on
    # we add headroom (still bounded by num_ctx) — otherwise a long chain-of-thought exhausts
    # the budget and the answer comes out empty, which then makes the phase-2 summary run on
    # empty content.
    answer_budget = num_predict or settings.CHAT_MAX_TOKENS
    options: LLMOptions = {
        # Reasoning shares the reply budget, so when thinking is on we add headroom so the answer
        # isn't starved. The context window is the SAME for both modes (settings.CHAT_CONTEXT_WINDOW)
        # so the answer model loads as a single Ollama instance — toggling thinking no longer forces
        # an expensive model reload at a different num_ctx.
        "num_predict": answer_budget + _THINKING_TOKEN_HEADROOM if think else answer_budget,
        "num_ctx": settings.CHAT_CONTEXT_WINDOW,
    }
    if extra_options:
        options.update(extra_options)  # type: ignore[typeddict-item]
    return {
        "model": model or settings.CHAT_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
        "options": options,
        # Reasoning models (gemma4, qwen3, …) stream their chain-of-thought in
        # `message.thinking` and leave `message.content` empty until the answer. With think
        # disabled (default) the reply lands directly in `content`; when enabled the caller
        # also surfaces the streamed reasoning. Ollama ignores this for non-reasoning models.
        "think": think,
        # Pin the model in VRAM so it doesn't unload after the default 5-minute idle and pay a
        # 60-80s cold reload on the next request. Keeps the demo responsive without changing the
        # shared Ollama service config.
        "keep_alive": -1,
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
            {
                "input": text,
                "model": settings.EMBED_MODEL,
                "options": {"num_gpu": settings.EMBED_NUM_GPU},
                # Pin the embedding model so it stays resident (never evicted by chat-model churn).
                "keep_alive": -1,
            },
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
        # Lazy import to avoid circular load (pipeline_instrumentation imports AIService).
        from app.services.pipeline_instrumentation import record_debug  # noqa: PLC0415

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
        language: str,
        entity: EntityRef,
        top_k: int,
        *,
        use_hyde: bool = False,
        hyde_text: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        hyde_prompt_kind: Literal["research_question", "topic_keyword"] = "research_question",
        vector_search_multiplier: int | None = None,
        hyde_num_predict: int | None = None,
        hyde_context_titles: list[str] | None = None,
    ) -> list[SimilarPublication]:
        """Embed the prompt (or a HyDE abstract) and return vector-similar publications for the entity.

        Raises:
            AIServiceConnectionError: If embedding request cannot reach the AI service.
            AIServiceResponseError: If embedding response is invalid or non-successful.
            PublicationsError: If vector lookup in Neo4j fails.
        """
        # Hybrid lexical leg: BM25 over the output_text index, fused with vector
        # hits by rank (RRF). Only for short topic-like queries — a long custom
        # prompt is not a useful Lucene query — and started before the embed call
        # so it overlaps the HyDE/embed latency. Exact-vocabulary matches anchor
        # the result set when the HyDE hypothetical drifts off-domain.
        fulltext_task = None
        if (
            settings.HYBRID_RETRIEVAL
            and prompt
            and len(prompt.strip()) <= HYBRID_QUERY_MAX_CHARS
        ):
            fulltext_task = asyncio.create_task(
                asyncio.to_thread(
                    self.publications.find_similar_by_fulltext,
                    prompt,
                    entity=entity,
                    top_k=top_k,
                )
            )

        if hyde_text is not None:
            text_to_embed = hyde_text or prompt
        elif use_hyde:
            text_to_embed = await self.generate_hypothetical_document(
                prompt,
                language,
                entity,
                context_titles=hyde_context_titles,
                hyde_prompt_kind=hyde_prompt_kind,
                num_predict=hyde_num_predict,
            )
        else:
            text_to_embed = prompt

        t_embed0 = time.perf_counter()
        embedding = await self.embed(text_to_embed)
        embed_ms = (time.perf_counter() - t_embed0) * 1000.0

        # Over-fetch when a year filter is active so dropping out-of-range rows still leaves top_k.
        year_filter_active = year_from is not None or year_to is not None
        mult = vector_search_multiplier if vector_search_multiplier is not None else VECTOR_SEARCH_MULTIPLIER
        fetch_limit = top_k * mult if year_filter_active else top_k

        t_db0 = time.perf_counter()
        rows = await asyncio.to_thread(
            self.publications.find_similar_by_vector,
            embedding,
            entity,
            top_k,
            fetch_limit=fetch_limit,
            search_k_multiplier=mult,
        )
        neo4j_ms = (time.perf_counter() - t_db0) * 1000.0

        if fulltext_task is not None:
            try:
                fulltext_rows = await fulltext_task
            except Exception:  # noqa: BLE001 — lexical leg is best-effort
                log.warning("hybrid fulltext leg failed; using vector-only results", exc_info=True)
                fulltext_rows = []
            if fulltext_rows:
                rows = _rrf_fuse(rows, fulltext_rows)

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
                top_k * mult,
            )
        # Surface per-phase timings + the retrieval-gate counts in the DebugPanel. Imported
        # lazily to avoid the pipeline_instrumentation ↔ services.ai circular import at module load.
        from app.services.pipeline_instrumentation import record_debug, record_timing  # noqa: PLC0415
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
            cosine = row.get("score")
            # Fulltext-only hybrid rows carry no cosine score; they passed an exact
            # keyword match instead, which is its own (lexical) grounding — the
            # cosine threshold does not apply to them.
            if cosine is None:
                score_ok = row.get("match_type") == "fulltext"
            else:
                score_ok = cosine >= settings.VECTOR_SIMILARITY_THRESHOLD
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
                "match_type": row.get("match_type"),
                "status": status,
            })

        if rows:
            scores = [r["score"] for r in rows if r.get("score") is not None]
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
        language: str,
        entity: EntityRef,
        context_titles: list[str] | None = None,
        *,
        context_publication_blocks: list[str] | None = None,
        hyde_prompt_kind: Literal["research_question", "topic_keyword"] = "research_question",
        num_predict: int | None = None,
    ) -> str:
        from app.services.pipeline_instrumentation import record_debug  # noqa: PLC0415

        # Topic-keyword runs need a distinct cache slot per prompt so unrelated topics never share HyDE output.
        cache_segment: str | None = None
        if hyde_prompt_kind == "topic_keyword":
            cache_segment = f"topic_kw:{hashlib.sha256(prompt.encode('utf-8')).hexdigest()}"

        cache_enabled = settings.HYDE_CACHE_TTL_SECONDS > 0
        cache_key = (
            _hyde_cache_key(
                entity.id,
                entity.type,
                language,
                context_titles,
                cache_segment=cache_segment,
                context_publication_blocks=context_publication_blocks,
            )
            if cache_enabled
            else None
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
        if context_publication_blocks:
            cleaned_blocks = [
                block.strip()
                for block in context_publication_blocks
                if block and block.strip()
            ][:_HYDE_CONTEXT_PUBLICATION_LIMIT]
            if cleaned_blocks:
                context_block = HYDE_CONTEXT_PUBLICATIONS_BLOCK_TEMPLATE.format(
                    entity_type=entity.type,
                    blocks="\n".join(cleaned_blocks),
                )
        elif context_titles:
            cleaned = [t.strip() for t in context_titles if t and t.strip()][:_HYDE_CONTEXT_TITLE_LIMIT]
            if cleaned:
                bullets = "\n".join(f"- {t}" for t in cleaned)
                context_block = HYDE_CONTEXT_BLOCK_TEMPLATE.format(entity_type=entity.type, titles=bullets)
        template = HYDE_PROMPT if hyde_prompt_kind == "research_question" else HYDE_PROMPT_TOPIC_KEYWORD
        system = template.format(
            entity_type=entity.type,
            entity_label=entity.label,
            context_block=context_block,
        )
        predict = num_predict if num_predict is not None else _HYDE_NUM_PREDICT
        payload = {
            "model": hyde_model(),
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {**LLM_OPTS_HYDE, "num_predict": predict},
            # HyDE uses a reasoning model (qwen3:1.7b); disabling chain-of-thought stops it
            # spending its small token budget on hidden reasoning and returning EMPTY content,
            # which would silently degrade HyDE to "embed the raw prompt". Ollama ignores the
            # flag for non-thinking models (verified harmless on gemma4), so it is safe always.
            "think": False,
            "keep_alive": -1,
        }
        try:
            result = await self._post(f"{settings.AI_SERVICE_URL}/api/chat", payload)
            # Strip any residual <think> block in case a model emits it inline despite think=False.
            content = _strip_reasoning(result.get("message", {}).get("content", ""))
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

    async def complete_chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        llm_options: dict | None = None,
        num_predict: int | None = None,
    ) -> str:
        """Non-streaming chat completion for structured extraction steps (e.g. topic mining)."""
        options: dict = {
            "num_predict": num_predict or settings.CHAT_MAX_TOKENS,
            "num_ctx": settings.CHAT_CONTEXT_WINDOW,
        }
        if llm_options:
            options.update(llm_options)
        payload = {
            "model": settings.CHAT_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": options,
            # Disable chain-of-thought so the answer lands in `content` (reasoning models otherwise
            # leave it empty), and keep the model warm to avoid cold-load latency.
            "think": False,
            "keep_alive": -1,
        }
        result = await self._post(f"{settings.AI_SERVICE_URL}/api/chat", payload)
        return result.get("message", {}).get("content", "") or ""

    # streaming_chat does not await anything — it returns a StreamingResponse immediately
    # and lets FastAPI drive the async generator inside it. `initial_event` is emitted
    # as a `debug` SSE frame before the token stream (used by the PIPELINE_DEBUG path).
    # `request_start` is a time.perf_counter() taken at handler entry so the streamer can
    # compute time-to-first-token spanning context build + LLM prefill.
    def streaming_chat(
        self,
        payload: LLMPayload,
        initial_event: dict | None = None,
        sources_event: list[dict] | None = None,
        entity_mentions_event: list[dict] | None = None,
        request_start: float | None = None,
    ) -> StreamingResponse:
        """Return a streaming chat response wrapper for FastAPI to consume."""
        return stream_llm_response(
            self.http_client, payload,
            initial_event=initial_event,
            sources_event=sources_event,
            entity_mentions_event=entity_mentions_event,
            request_start=request_start,
        )

    async def _model_supports_thinking(self, model_name: str) -> bool:
        """Ask Ollama /api/show whether the model has the `thinking` capability.

        Falls back to the family heuristic when the endpoint is unavailable or
        the capabilities array is missing (older Ollama versions).
        """
        try:
            resp = await self.http_client.post(
                f"{settings.AI_SERVICE_URL}/api/show",
                json={"name": model_name},
                timeout=10.0,
            )
            resp.raise_for_status()
            capabilities = resp.json().get("capabilities")
            if isinstance(capabilities, list):
                return "thinking" in capabilities
        except Exception:  # noqa: BLE001 — capability probe is best-effort
            pass
        return supports_thinking(model_name)

    async def list_models(self) -> list[dict]:
        """Return user-selectable chat models from Ollama.

        Excludes internal retrieval models (any embedder, the dedicated HyDE model) and
        the small qwen3 chat variants, whose answer quality is below the bar for the
        picker. ``CHAT_MODEL`` itself is never filtered out, so the configured default
        always stays selectable. Each entry carries an optional ``generation`` tag
        ("new"/"old") that the picker renders as a badge: gemma4 is the current product
        model, command-r the previous one kept for comparison.
        """
        try:
            resp = await self.http_client.get(
                f"{settings.AI_SERVICE_URL}/api/tags",
                timeout=10.0,
            )
            resp.raise_for_status()
            models = resp.json().get("models", [])

            def hidden(name: str) -> bool:
                if name == settings.CHAT_MODEL:
                    return False
                # "embed" filters every embedding model still pulled in Ollama
                # (qwen3-embedding, snowflake-arctic-embed2, …), not just the
                # currently configured one.
                if "embed" in name.lower():
                    return True
                # The HyDE helper and the other small qwen3 variants are not
                # answer-quality models.
                if name == settings.HYDE_MODEL or name.lower().startswith("qwen3"):
                    return True
                return False

            selectable = [
                m["name"] for m in models if m.get("name") and not hidden(m["name"])
            ]
            flags = await asyncio.gather(
                *(self._model_supports_thinking(name) for name in selectable)
            )
            return [
                {
                    "id": name,
                    "label": name,
                    "supports_thinking": flag,
                    "generation": _model_generation(name),
                }
                for name, flag in zip(selectable, flags)
            ]
        except Exception:
            return [
                {
                    "id": settings.CHAT_MODEL,
                    "label": settings.CHAT_MODEL,
                    "supports_thinking": supports_thinking(settings.CHAT_MODEL),
                    "generation": _model_generation(settings.CHAT_MODEL),
                }
            ]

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
