# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared orchestration for T1/T2 topic mining across product pipelines.

Several pipelines need the same two-phase topic workflow:

  T1 — LLM extracts short topic labels per publication (batched JSON).
  T2/T3 — Embeddings merge synonyms, counts pick the top themes, lines are formatted.

This module wires those steps together so ``top_topics``, layman/CV, and any future
consumer do not duplicate the sequence. It also owns an optional **entity-level result
cache** that stores the full T1+T2 output (ranked lines + debug + rows) so repeat
requests for the same entity skip the expensive LLM and embed phases.

Callers pass in the publication pool they already fetched (A1/A5); this module does
not read Neo4j itself.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import OrderedDict
from typing import Any, Literal

from app.config import settings
from app.pipelines.models import PublicationWithAbstract
from app.pipelines.steps.t_topic_mining import (
    ExtractTopicsFromPublicationBatches,
    RankResearchTopicsFromExtractions,
)
from app.services.ai import AIService
from app.utils.topic_mining import (
    PublicationTopicInput,
    TopicRankRow,
    titles_by_doc_index_from_inputs,
    wrap_precomputed_research_areas_section,
)

# --- Entity-level topic mining result cache ------------------------------------
#
# T1 already has a per-batch JSON cache in t_topic_mining.py; this cache sits one
# level higher and stores the **finished** ranked-topic output for an entire entity
# request. A hit avoids all T1 batches and all T2 embed calls.
#
# Pattern mirrors the T1 cache and HyDE cache in ai.py: OrderedDict + monotonic TTL
# + LRU eviction when TOPIC_MINING_RESULT_CACHE_MAX_ENTRIES is exceeded.

# Maps cache key → (ranked_lines, debug_dict, topic_rows, expiry_timestamp).
_topic_mining_result_cache: OrderedDict[str, tuple[list[str], dict[str, Any], list[TopicRankRow], float]] = (
    OrderedDict()
)
# Guards concurrent reads/writes from parallel pipeline requests on the same worker.
_topic_mining_result_cache_lock = asyncio.Lock()


def topic_mining_pool_fingerprint(items: list[PublicationWithAbstract]) -> str:
    """Hash the ordered DOI list so cache keys change when the mined pool changes.

    The pool is assumed to be in year_desc order (same order T1 uses for Document [N]
    indices). Any sampling, year filter, or new publication that alters the DOI
    sequence produces a different fingerprint and therefore a cache miss.
    """
    payload = "\n".join(item.publication.doi for item in items).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def topic_mining_result_cache_key(
    *,
    entity_id: str,
    entity_type: Literal["person", "organization"],
    language: str,
    year_from: int | None,
    year_to: int | None,
    pool_fingerprint: str,
) -> str:
    """Build a stable cache key for a full T1+T2 ranked-topic run.

    Combines entity identity, request filters, and the publication-pool fingerprint so
    the same person/org with the same year window and same mined papers reuses cached
    ranked lines. The fingerprint suffix may also encode formatting flags (e.g. whether
    publication counts appear in pre-ranked lines).
    """
    parts = [
        entity_id,
        entity_type,
        language,
        str(year_from),
        str(year_to),
        pool_fingerprint,
    ]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def _topic_mining_result_cache_evict_expired_unlocked() -> None:
    """Drop expired result-cache entries; caller must hold ``_topic_mining_result_cache_lock``."""
    now = time.monotonic()
    stale = [
        key
        for key, (_, _, _, expiry) in _topic_mining_result_cache.items()
        if expiry <= now
    ]
    for key in stale:
        del _topic_mining_result_cache[key]


async def clear_topic_mining_result_cache() -> None:
    """Clear the entity-level topic mining cache (tests and admin/debug)."""
    async with _topic_mining_result_cache_lock:
        _topic_mining_result_cache.clear()


def publication_topic_inputs_from_items(
    items: list[PublicationWithAbstract],
) -> list[PublicationTopicInput]:
    """Build 1-based T1 inputs from publication rows (year_desc order).

    T1 prompts refer to publications as ``Document [1]``, ``Document [2]``, etc.
    Those indices must match the order of ``items`` and the sources list the
    pipeline exposes to the frontend.
    """
    return [
        PublicationTopicInput(
            doc_index=i + 1,
            title=item.publication.title or "",
            abstract=item.resolved_abstract or "",
        )
        for i, item in enumerate(items)
    ]


async def mine_ranked_research_topics(
    *,
    ai: AIService,
    items: list[PublicationWithAbstract],
    language: str,
    extract_step: ExtractTopicsFromPublicationBatches | None = None,
    rank_step: RankResearchTopicsFromExtractions | None = None,
    entity_id: str | None = None,
    entity_type: Literal["person", "organization"] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    use_result_cache: bool = True,
    include_publication_count_in_lines: bool = True,
) -> tuple[list[str], dict[str, Any], list[TopicRankRow]]:
    """Run T1 then T2/T3 on ``items`` and return ranked lines, debug, and rank rows.

    Returns:
        ranked_lines: Pre-formatted strings for the ranked-list LLM pass or synthesis
            context (e.g. ``1. **biology** — examples: ... — supporting documents: [1][2]``).
        debug: Counters for the DebugPanel (doc counts, canonical label counts, cache hit).
        topic_rows: Structured ``TopicRankRow`` objects for evidence selection in layman.

    The result cache only activates when ``entity_id`` and ``entity_type`` are supplied
    (as ``TopResearchTopicsPipeline`` does). Layman/CV pass ``use_result_cache=False``
    because they may mine a different pool or remap citation indices after selection.
    """
    if not items:
        return [], {
            "topic_extraction_doc_count": 0,
            "topic_raw_label_count": 0,
            "topic_canonical_count": 0,
            "topic_filtered_below_min_count": 0,
        }, []

    # --- Optional entity-level cache lookup --------------------------------------
    # Requires entity context plus a non-zero TTL in settings. Disable via
    # TOPIC_MINING_RESULT_CACHE_TTL_SECONDS=0 or use_result_cache=False.
    cache_enabled = (
        use_result_cache
        and settings.TOPIC_MINING_RESULT_CACHE_TTL_SECONDS > 0
        and entity_id is not None
        and entity_type is not None
    )
    cache_key: str | None = None
    if cache_enabled:
        cache_key = topic_mining_result_cache_key(
            entity_id=entity_id,
            entity_type=entity_type,
            language=language,
            year_from=year_from,
            year_to=year_to,
            pool_fingerprint=(
                f"{topic_mining_pool_fingerprint(items)}:"
                f"count_in_lines={int(include_publication_count_in_lines)}"
            ),
        )
        async with _topic_mining_result_cache_lock:
            _topic_mining_result_cache_evict_expired_unlocked()
            cached = _topic_mining_result_cache.get(cache_key)
            if cached is not None and time.monotonic() < cached[3]:
                # LRU touch: recently used keys survive eviction longer.
                _topic_mining_result_cache.move_to_end(cache_key)
                lines, debug, rows, _ = cached
                hit_debug = dict(debug)
                hit_debug["topic_mining_result_cache_hit"] = True
                return list(lines), hit_debug, list(rows)

    # --- T1 extraction then T2/T3 ranking ----------------------------------------
    # Callers may inject pre-built steps (unit tests); production uses defaults.
    extractor = extract_step or ExtractTopicsFromPublicationBatches(ai)
    ranker = rank_step or RankResearchTopicsFromExtractions(ai)
    pub_inputs = publication_topic_inputs_from_items(items)
    extractions = await extractor.run(publications=pub_inputs, language=language)
    title_lookup = titles_by_doc_index_from_inputs(pub_inputs)
    lines, debug, rows = await ranker.run(
        extractions=extractions,
        titles_by_doc_index=title_lookup,
        include_publication_count_in_lines=include_publication_count_in_lines,
    )
    debug = dict(debug)
    debug["topic_mining_result_cache_hit"] = False

    # --- Store result for repeat entity requests ---------------------------------
    if cache_enabled and cache_key is not None:
        async with _topic_mining_result_cache_lock:
            _topic_mining_result_cache_evict_expired_unlocked()
            while (
                len(_topic_mining_result_cache)
                >= settings.TOPIC_MINING_RESULT_CACHE_MAX_ENTRIES
            ):
                # Evict oldest entry when at capacity (OrderedDict FIFO).
                _topic_mining_result_cache.popitem(last=False)
            _topic_mining_result_cache[cache_key] = (
                list(lines),
                dict(debug),
                list(rows),
                time.monotonic() + settings.TOPIC_MINING_RESULT_CACHE_TTL_SECONDS,
            )
            _topic_mining_result_cache.move_to_end(cache_key)

    return lines, debug, rows


async def mine_precomputed_research_areas_section(
    *,
    ai: AIService,
    items: list[PublicationWithAbstract],
    language: str,
    extract_step: ExtractTopicsFromPublicationBatches | None = None,
    rank_step: RankResearchTopicsFromExtractions | None = None,
) -> tuple[str, dict[str, Any]]:
    """Return a wrapped research-areas context block for layman/CV synthesis prompts.

    Runs the same T1/T2 pipeline as top-research-topics but:
    - Skips the entity result cache (pool or citation remap may differ per path).
    - Omits publication counts from pre-ranked lines (user-facing synthesis text).
    - Wraps lines in the ``Pre-computed research areas`` header expected by E1.
    """
    lines, debug, _rows = await mine_ranked_research_topics(
        ai=ai,
        items=items,
        language=language,
        extract_step=extract_step,
        rank_step=rank_step,
        use_result_cache=False,
        include_publication_count_in_lines=False,
    )
    return wrap_precomputed_research_areas_section(lines), debug
