# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""T-series steps for top-research-topics mining (T1 extraction, T2 ranking).

T1 calls the LLM in batches to extract short topic labels per publication (JSON).
T2 embeds those labels, merges synonyms, counts supporting papers, and formats
pre-ranked lines for ranked-list pipelines or synthesis context blocks (layman/CV).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict

from app.config import LLM_OPTS_FACTUAL_LIST, settings
from app.pipelines.base import PipelineStep
from app.pipelines.constants import (
    TOPIC_CANONICAL_SIMILARITY,
    TOPIC_EXTRACTION_BATCH_SIZE,
    TOPIC_EXTRACTION_LARGE_POOL_THRESHOLD,
    TOPIC_EXTRACTION_MAX_TOPICS_PER_PUB,
    TOPIC_LEXICAL_OVERLAP_THRESHOLD,
    TOPIC_MIN_PUBLICATION_COUNT,
    TOPIC_RANKED_CITATION_OVERLAP,
    TOPIC_RANKED_LIST_MAX_ROWS,
    TOPIC_RANKED_MAX_CITATIONS,
    TOPIC_RANKED_MAX_EXAMPLE_TITLES,
)
from app.prompts import (
    LANGUAGE_ADJECTIVES,
    TOPIC_EXTRACTION_SYSTEM_PROMPT,
    TOPIC_EXTRACTION_USER_TEMPLATE,
)
from app.services.ai import AIService
from app.utils.topic_mining import (
    PublicationTopicInput,
    TopicRankRow,
    build_topic_rank_rows,
    canonicalize_topic_labels,
    format_publications_for_extraction_batch,
    format_topic_ranked_lines,
    parse_topic_extraction_json,
    split_publication_batches,
)

log = logging.getLogger(__name__)

# --- T1 LLM settings -----------------------------------------------------------

# Conservative token cap for JSON-only batch extraction responses.
_TOPIC_EXTRACTION_NUM_PREDICT = 2048

# --- T1 in-memory cache (mirrors HyDE cache pattern in ai.py) ------------------

# Maps a batch-content hash to (raw JSON string, expiry timestamp).
_topic_extraction_cache: OrderedDict[str, tuple[str, float]] = OrderedDict()
_topic_extraction_cache_lock = asyncio.Lock()


def _topic_extraction_cache_key(
    language: str,
    batch: list[PublicationTopicInput],
    max_topics_per_pub: int,
) -> str:
    """Build a stable cache key for one T1 extraction batch.

    Includes language, per-pub limits, and every title/abstract so a changed
    publication pool never reuses stale extraction JSON.
    """
    parts = [language, str(max_topics_per_pub)]
    for pub in batch:
        parts.append(f"{pub.doc_index}\x00{pub.title}\x00{pub.abstract}")
    payload = "\x00".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _topic_extraction_cache_evict_expired_unlocked() -> None:
    """Drop expired T1 cache entries; caller must hold ``_topic_extraction_cache_lock``."""
    now = time.monotonic()
    stale = [key for key, (_, expiry) in _topic_extraction_cache.items() if expiry <= now]
    for key in stale:
        del _topic_extraction_cache[key]


async def clear_topic_extraction_cache() -> None:
    """Clear the T1 extraction cache (tests and admin/debug)."""
    async with _topic_extraction_cache_lock:
        _topic_extraction_cache.clear()


class ExtractTopicsFromPublicationBatches(PipelineStep):
    """T1 — LLM topic extraction over publications in parallel batches.

    Each batch returns JSON like ``[{"doc": 1, "topics": ["machine learning"]}, ...]``.
    Results from all batches are merged and sorted by document index so downstream
    ranking stays deterministic regardless of batch completion order.
    """

    code = "T1"
    name = "extractTopicsFromPublicationBatches"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        publications: list[PublicationTopicInput],
        language: str = "en",
        batch_size: int = TOPIC_EXTRACTION_BATCH_SIZE,
        max_topics_per_pub: int = TOPIC_EXTRACTION_MAX_TOPICS_PER_PUB,
        parallel_batches: int | None = None,
    ) -> list[tuple[int, list[str]]]:
        """Return merged (doc_index, raw_topic_labels) pairs from all batches."""
        if not publications:
            return []

        # System prompt is shared across batches; only the publication block varies.
        language_label = LANGUAGE_ADJECTIVES.get(language, language)
        system_prompt = TOPIC_EXTRACTION_SYSTEM_PROMPT.format(
            max_topics=max_topics_per_pub,
            language=language_label,
        )
        batches = split_publication_batches(publications, batch_size)
        # Concurrency is env-tunable via settings (see app.config.Settings).
        effective_parallel = max(
            1,
            parallel_batches
            if parallel_batches is not None
            else settings.TOPIC_EXTRACTION_PARALLEL_BATCHES,
        )
        if len(publications) > TOPIC_EXTRACTION_LARGE_POOL_THRESHOLD:
            effective_parallel = max(
                effective_parallel,
                settings.TOPIC_EXTRACTION_PARALLEL_BATCHES,
            )
        # Semaphore caps concurrent LLM calls so large careers do not flood Ollama.
        semaphore = asyncio.Semaphore(effective_parallel)

        async def _process_batch(
            batch: list[PublicationTopicInput],
        ) -> list[tuple[int, list[str]]]:
            async with semaphore:
                return await self._extract_one_batch(
                    batch=batch,
                    language=language,
                    system_prompt=system_prompt,
                    max_topics_per_pub=max_topics_per_pub,
                )

        # Run batches concurrently, then flatten and sort for stable doc order.
        batch_results = await asyncio.gather(
            *[_process_batch(batch) for batch in batches]
        )
        merged: list[tuple[int, list[str]]] = []
        for parsed in batch_results:
            merged.extend(parsed)
        merged.sort(key=lambda pair: pair[0])
        return merged

    async def _extract_one_batch(
        self,
        *,
        batch: list[PublicationTopicInput],
        language: str,
        system_prompt: str,
        max_topics_per_pub: int,
    ) -> list[tuple[int, list[str]]]:
        """Extract topics for a single batch, using the in-memory cache when enabled."""
        cache_enabled = settings.TOPIC_EXTRACTION_CACHE_TTL_SECONDS > 0
        cache_key = (
            _topic_extraction_cache_key(language, batch, max_topics_per_pub)
            if cache_enabled
            else None
        )
        raw: str | None = None
        cache_hit = False

        # Cache lookup: skip the LLM when this exact batch was extracted recently.
        if cache_enabled and cache_key is not None:
            async with _topic_extraction_cache_lock:
                _topic_extraction_cache_evict_expired_unlocked()
                cached = _topic_extraction_cache.get(cache_key)
                if cached is not None and time.monotonic() < cached[1]:
                    _topic_extraction_cache.move_to_end(cache_key)
                    raw = cached[0]
                    cache_hit = True

        if raw is None:
            # Non-streaming LLM call at temperature 0 for structured JSON output.
            user_prompt = TOPIC_EXTRACTION_USER_TEMPLATE.format(
                publications_block=format_publications_for_extraction_batch(batch),
            )
            try:
                raw = await self.ai.complete_chat(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    llm_options=LLM_OPTS_FACTUAL_LIST,
                    num_predict=_TOPIC_EXTRACTION_NUM_PREDICT,
                )
            except Exception:
                # Degrade gracefully: one failed batch must not abort the whole pipeline.
                log.warning("T1 topic extraction failed for a batch; skipping.", exc_info=True)
                return []
            if cache_enabled and cache_key is not None and raw:
                async with _topic_extraction_cache_lock:
                    _topic_extraction_cache_evict_expired_unlocked()
                    while (
                        len(_topic_extraction_cache)
                        >= settings.TOPIC_EXTRACTION_CACHE_MAX_ENTRIES
                    ):
                        _topic_extraction_cache.popitem(last=False)
                    _topic_extraction_cache[cache_key] = (
                        raw,
                        time.monotonic() + settings.TOPIC_EXTRACTION_CACHE_TTL_SECONDS,
                    )
                    _topic_extraction_cache.move_to_end(cache_key)

        # Parse JSON; empty or malformed output yields no topics for this batch.
        parsed = parse_topic_extraction_json(raw or "")
        if not parsed and not cache_hit:
            log.warning("T1 returned no parseable JSON for a batch.")
        return parsed


class RankResearchTopicsFromExtractions(PipelineStep):
    """T2/T3 — embed, canonicalize, count, and format pre-ranked topic lines.

    T2 merges synonymous raw labels via embedding cosine similarity.
    T3 counts unique publications per canonical topic, applies the minimum-count
    filter, picks citation indices and example titles, then formats ranked lines.
    """

    code = "T2"
    name = "rankResearchTopicsFromExtractions"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        extractions: list[tuple[int, list[str]]],
        titles_by_doc_index: dict[int, str] | None = None,
        similarity_threshold: float = TOPIC_CANONICAL_SIMILARITY,
        top_n: int = TOPIC_RANKED_LIST_MAX_ROWS,
        max_citations: int = TOPIC_RANKED_MAX_CITATIONS,
        min_publication_count: int = TOPIC_MIN_PUBLICATION_COUNT,
        max_example_titles: int = TOPIC_RANKED_MAX_EXAMPLE_TITLES,
        include_publication_count_in_lines: bool = True,
    ) -> tuple[list[str], dict[str, int | float | bool], list[TopicRankRow]]:
        """Return formatted ranked lines, debug counters, and ranked ``TopicRankRow`` objects."""
        doc_count = len({doc for doc, _ in extractions})
        all_labels = [topic for _, topics in extractions for topic in topics]
        if not all_labels:
            return [], {
                "topic_extraction_doc_count": doc_count,
                "topic_raw_label_count": 0,
                "topic_canonical_count": 0,
                "topic_filtered_below_min_count": 0,
            }, []

        # Embed each unique raw label so similar phrases can be merged deterministically.
        unique_labels = sorted({label.strip() for label in all_labels if label.strip()})
        embed_parallel = max(1, settings.TOPIC_EMBED_PARALLEL)
        embed_semaphore = asyncio.Semaphore(embed_parallel)

        async def _embed_label(label: str) -> tuple[str, list[float]]:
            async with embed_semaphore:
                return label, await self.ai.embed(label)

        embed_results = await asyncio.gather(*[_embed_label(label) for label in unique_labels])
        embeddings: dict[str, list[float]] = dict(embed_results)

        label_to_canonical = canonicalize_topic_labels(
            all_labels,
            embeddings,
            similarity_threshold=similarity_threshold,
            lexical_overlap_threshold=TOPIC_LEXICAL_OVERLAP_THRESHOLD,
        )

        # Count how many canonical topics would be dropped by the min-publication filter.
        docs_by_canonical: dict[str, set[int]] = {}
        for doc_index, raw_topics in extractions:
            for topic in raw_topics:
                if topic not in label_to_canonical:
                    continue
                canonical = label_to_canonical[topic]
                docs_by_canonical.setdefault(canonical, set()).add(doc_index)
        filtered_below_min = sum(
            1
            for doc_indices in docs_by_canonical.values()
            if len(doc_indices) < min_publication_count
        )

        # Build ranked rows with example titles, citation indices, and diversity filter.
        rows, skipped_for_diversity = build_topic_rank_rows(
            extractions,
            label_to_canonical,
            top_n=top_n,
            max_citations=max_citations,
            min_publication_count=min_publication_count,
            titles_by_doc_index=titles_by_doc_index,
            max_example_titles=max_example_titles,
            embeddings=embeddings,
            citation_overlap_threshold=TOPIC_RANKED_CITATION_OVERLAP,
            label_similarity_threshold=similarity_threshold,
        )
        debug: dict[str, int | float | bool] = {
            "topic_extraction_doc_count": doc_count,
            "topic_raw_label_count": len(unique_labels),
            "topic_canonical_count": len({label_to_canonical[l] for l in unique_labels}),
            "topic_filtered_below_min_count": filtered_below_min,
            "topic_skipped_for_low_diversity": skipped_for_diversity,
        }
        return (
            format_topic_ranked_lines(
                rows,
                include_publication_count=include_publication_count_in_lines,
            ),
            debug,
            rows,
        )
