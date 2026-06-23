# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Deterministic helpers for top-research-topics mining (T2/T3 phases).

After T1 extracts raw topic labels per publication, these functions canonicalize
synonyms via embedding similarity, count supporting publications, rank the top
themes, and format pre-ranked lines for the ranked-list LLM pass.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from app.schemas.entities import Publication


@dataclass(frozen=True)
class PublicationTopicInput:
    """One budget-fitted publication with its Document [N] index (1-based)."""

    doc_index: int
    title: str
    abstract: str


@dataclass(frozen=True)
class TopicRankRow:
    """One canonical research topic after aggregation and ranking."""

    canonical_name: str
    publication_count: int
    supporting_doc_indices: list[int]
    example_titles: list[str]


def _publication_year_sort_key(publication: Publication) -> tuple[int, int, str]:
    """Sort key for year_desc ordering (missing years sink to the bottom)."""
    year = publication.year
    if year is None:
        return (0, 0, publication.doi)
    return (1, year, publication.doi)


def sample_publications_stratified_by_year(
    publications: list[Publication],
    *,
    limit: int,
    year_buckets: int,
) -> tuple[list[Publication], dict[str, int | bool]]:
    """Return a year-stratified subset capped at *limit* plus sampling debug metadata.

    Publications are assumed to arrive in year_desc order. When the input exceeds
    *limit*, each year bucket contributes evenly (newest-first within the bucket)
    and any remaining slots are filled from the global newest tail.
    """
    if limit <= 0:
        raise ValueError("limit must be positive")
    if len(publications) <= limit:
        return publications, {
            "topic_mining_sampled": False,
            "topic_mining_sample_pool_count": len(publications),
            "topic_mining_original_pool_count": len(publications),
        }

    years = [publication.year for publication in publications if publication.year is not None]
    if not years:
        # Without years, fall back to the newest slice only.
        sampled = publications[:limit]
        return sampled, {
            "topic_mining_sampled": True,
            "topic_mining_sample_pool_count": len(sampled),
            "topic_mining_original_pool_count": len(publications),
        }

    min_year = min(years)
    max_year = max(years)
    bucket_count = max(1, year_buckets)
    span = max_year - min_year + 1
    bucket_width = max(1, (span + bucket_count - 1) // bucket_count)

    def bucket_for_year(year: int | None) -> int:
        if year is None:
            return 0
        if year < min_year:
            return 0
        bucket_index = (year - min_year) // bucket_width
        return min(bucket_index, bucket_count - 1)

    # Preserve year_desc order inside each bucket.
    buckets: dict[int, list[Publication]] = defaultdict(list)
    for publication in publications:
        buckets[bucket_for_year(publication.year)].append(publication)

    per_bucket = limit // bucket_count
    remainder = limit - per_bucket * bucket_count
    selected: list[Publication] = []
    selected_dois: set[str] = set()

    # Allocate from newest year buckets first so recent work stays well represented.
    for bucket_index in sorted(buckets.keys(), reverse=True):
        bucket_take = per_bucket + (1 if remainder > 0 else 0)
        if remainder > 0:
            remainder -= 1
        for publication in buckets[bucket_index][:bucket_take]:
            if publication.doi in selected_dois:
                continue
            selected.append(publication)
            selected_dois.add(publication.doi)

    # Top up from the global year_desc list when buckets are sparse.
    if len(selected) < limit:
        for publication in publications:
            if publication.doi in selected_dois:
                continue
            selected.append(publication)
            selected_dois.add(publication.doi)
            if len(selected) >= limit:
                break

    selected.sort(key=_publication_year_sort_key, reverse=True)
    return selected, {
        "topic_mining_sampled": True,
        "topic_mining_sample_pool_count": len(selected),
        "topic_mining_original_pool_count": len(publications),
    }


def split_publication_batches(
    publications: list[PublicationTopicInput],
    batch_size: int,
) -> list[list[PublicationTopicInput]]:
    """Split publications into fixed-size batches for T1 LLM extraction."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    return [
        publications[i : i + batch_size]
        for i in range(0, len(publications), batch_size)
    ]


def format_publications_for_extraction_batch(
    publications: list[PublicationTopicInput],
) -> str:
    """Render publication blocks for the T1 extraction user prompt."""
    blocks: list[str] = []
    for pub in publications:
        block = f"Document [{pub.doc_index}]\nTitle: {pub.title or '(untitled)'}"
        if pub.abstract:
            block += f"\nAbstract: {pub.abstract}"
        blocks.append(block)
    return "\n\n".join(blocks)


def _strip_json_fence(text: str) -> str:
    """Remove optional markdown code fences wrapping JSON from LLM output."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def parse_topic_extraction_json(text: str) -> list[tuple[int, list[str]]]:
    """Parse T1 JSON output into (doc_index, topic_labels) pairs.

    Malformed or empty input returns an empty list so callers can degrade gracefully.
    """
    if not text or not text.strip():
        return []
    try:
        payload = json.loads(_strip_json_fence(text))
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    result: list[tuple[int, list[str]]] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        doc = entry.get("doc")
        topics = entry.get("topics")
        if not isinstance(doc, int) or doc < 1:
            continue
        if not isinstance(topics, list):
            continue
        cleaned = [
            t.strip()
            for t in topics
            if isinstance(t, str) and t.strip()
        ]
        result.append((doc, cleaned))
    return result


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two embedding vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


# Scope and function words stripped before lexical label-merging in T2.
_TOPIC_MERGE_STOPWORDS = frozenset({
    "a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "with", "by",
    "global", "regional", "national", "international", "worldwide", "local",
})


def _content_tokens(label: str) -> set[str]:
    """Return lowercase content tokens for lexical similarity checks."""
    return {
        token
        for token in re.split(r"\W+", label.lower())
        if token and token not in _TOPIC_MERGE_STOPWORDS
    }


def _labels_merge_lexically(
    left: str,
    right: str,
    *,
    overlap_threshold: float,
) -> bool:
    """Return True when two labels are near-duplicates by token overlap."""
    left_tokens = _content_tokens(left)
    right_tokens = _content_tokens(right)
    if not left_tokens or not right_tokens:
        return False
    shared = left_tokens & right_tokens
    if not shared:
        return False
    union_size = len(left_tokens | right_tokens)
    if union_size == 0:
        return False
    jaccard = len(shared) / union_size
    if jaccard >= overlap_threshold:
        return True
    # One-word variants of the same stem (e.g. "global burden" vs "burden of disease").
    if min(len(left_tokens), len(right_tokens)) <= 1:
        return True
    return False


class _UnionFind:
    """Disjoint-set structure for deterministic transitive label clustering."""

    def __init__(self, items: list[str]) -> None:
        self._parent = {item: item for item in items}

    def find(self, item: str) -> str:
        """Return the root representative for *item* with path compression."""
        parent = self._parent[item]
        if parent != item:
            self._parent[item] = self.find(parent)
        return self._parent[item]

    def union(self, left: str, right: str) -> None:
        """Merge the sets containing *left* and *right*."""
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            # Tie-break roots alphabetically so clustering stays deterministic.
            if left_root < right_root:
                self._parent[right_root] = left_root
            else:
                self._parent[left_root] = right_root


def _labels_merge_by_embedding(
    left: str,
    right: str,
    embeddings: dict[str, list[float]],
    *,
    similarity_threshold: float,
) -> bool:
    """Return True when two label embeddings exceed the cosine-similarity floor."""
    left_vec = embeddings.get(left)
    right_vec = embeddings.get(right)
    if left_vec is None or right_vec is None:
        return False
    return cosine_similarity(left_vec, right_vec) >= similarity_threshold


def _should_merge_topic_labels(
    left: str,
    right: str,
    embeddings: dict[str, list[float]],
    *,
    similarity_threshold: float,
    lexical_overlap_threshold: float,
) -> bool:
    """Return True when embedding or lexical rules say two labels are the same theme."""
    if _labels_merge_by_embedding(
        left,
        right,
        embeddings,
        similarity_threshold=similarity_threshold,
    ):
        return True
    return _labels_merge_lexically(
        left,
        right,
        overlap_threshold=lexical_overlap_threshold,
    )


def canonicalize_topic_labels(
    labels: list[str],
    embeddings: dict[str, list[float]],
    *,
    similarity_threshold: float,
    lexical_overlap_threshold: float = 0.5,
) -> dict[str, str]:
    """Union-find clustering: map each raw label to a canonical representative.

    Labels are compared pairwise in sorted order so cluster assignment is
    deterministic. The canonical name is the most frequent raw label in the
    cluster; ties break alphabetically on the canonical candidate.
    """
    unique = sorted({label.strip() for label in labels if label and label.strip()})
    if not unique:
        return {}

    label_counts = Counter(label.strip() for label in labels if label and label.strip())
    union_find = _UnionFind(unique)
    for left_index, left in enumerate(unique):
        for right in unique[left_index + 1 :]:
            if _should_merge_topic_labels(
                left,
                right,
                embeddings,
                similarity_threshold=similarity_threshold,
                lexical_overlap_threshold=lexical_overlap_threshold,
            ):
                union_find.union(left, right)

    clusters: dict[str, list[str]] = defaultdict(list)
    for label in unique:
        clusters[union_find.find(label)].append(label)

    canonical_map: dict[str, str] = {}
    for cluster in clusters.values():
        canonical = sorted(
            cluster,
            key=lambda label: (-label_counts[label], label.lower()),
        )[0]
        for label in cluster:
            canonical_map[label] = canonical
    return canonical_map


def citation_set_jaccard(left: list[int], right: list[int]) -> float:
    """Jaccard similarity between two supporting-document index lists."""
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    union_size = len(left_set | right_set)
    if union_size == 0:
        return 0.0
    return len(left_set & right_set) / union_size


def select_diverse_topic_rows(
    rows: list[TopicRankRow],
    *,
    top_n: int,
    embeddings: dict[str, list[float]] | None = None,
    citation_overlap_threshold: float = 0.5,
    label_similarity_threshold: float = 0.82,
) -> tuple[list[TopicRankRow], int]:
    """Greedily pick up to *top_n* rows while skipping near-duplicate themes.

    A candidate is skipped when its supporting documents or label embedding
    overlaps an already-selected row beyond the configured thresholds.
    """
    if top_n <= 0:
        return [], len(rows)
    selected: list[TopicRankRow] = []
    skipped = 0
    for row in rows:
        if len(selected) >= top_n:
            break
        is_duplicate = False
        for kept in selected:
            if citation_set_jaccard(
                row.supporting_doc_indices,
                kept.supporting_doc_indices,
            ) >= citation_overlap_threshold:
                is_duplicate = True
                break
            if embeddings is not None and _labels_merge_by_embedding(
                row.canonical_name,
                kept.canonical_name,
                embeddings,
                similarity_threshold=label_similarity_threshold,
            ):
                is_duplicate = True
                break
        if is_duplicate:
            skipped += 1
            continue
        selected.append(row)
    return selected, skipped


def build_topic_rank_rows(
    extractions: list[tuple[int, list[str]]],
    label_to_canonical: dict[str, str],
    *,
    top_n: int,
    max_citations: int,
    min_publication_count: int = 1,
    titles_by_doc_index: dict[int, str] | None = None,
    max_example_titles: int = 3,
    embeddings: dict[str, list[float]] | None = None,
    citation_overlap_threshold: float | None = None,
    label_similarity_threshold: float | None = None,
) -> tuple[list[TopicRankRow], int]:
    """Count publications per canonical topic and return the top *top_n* diverse rows.

    Returns the selected rows and how many candidates were skipped for low diversity.
    """
    docs_by_canonical: dict[str, set[int]] = defaultdict(set)
    for doc_index, raw_topics in extractions:
        canonicals = {
            label_to_canonical[topic]
            for topic in raw_topics
            if topic in label_to_canonical
        }
        for canonical in canonicals:
            docs_by_canonical[canonical].add(doc_index)

    title_lookup = titles_by_doc_index or {}
    rows: list[TopicRankRow] = []
    for canonical, doc_indices in docs_by_canonical.items():
        count = len(doc_indices)
        if count < min_publication_count:
            continue
        ordered_docs = sorted(doc_indices)
        example_titles: list[str] = []
        for doc_idx in ordered_docs:
            title = (title_lookup.get(doc_idx) or "").strip()
            if title and title not in example_titles:
                example_titles.append(title)
            if len(example_titles) >= max_example_titles:
                break
        rows.append(
            TopicRankRow(
                canonical_name=canonical,
                publication_count=count,
                supporting_doc_indices=ordered_docs[:max_citations],
                example_titles=example_titles,
            )
        )
    rows.sort(key=lambda row: (-row.publication_count, row.canonical_name.lower()))
    if citation_overlap_threshold is None:
        return rows[:top_n], 0
    selected, skipped = select_diverse_topic_rows(
        rows,
        top_n=top_n,
        embeddings=embeddings,
        citation_overlap_threshold=citation_overlap_threshold,
        label_similarity_threshold=label_similarity_threshold or 0.82,
    )
    return selected, skipped


def format_citation_block(doc_indices: list[int]) -> str:
    """Join Document [N] indices as bare bracket citations for ranked lines."""
    return "".join(f"[{idx}]" for idx in doc_indices)


def format_topic_ranked_line(
    rank: int,
    row: TopicRankRow,
    *,
    include_publication_count: bool = True,
) -> str:
    """Format one pre-ranked topic row for the ranked-list context section."""
    citations = format_citation_block(row.supporting_doc_indices)
    if include_publication_count:
        parts = [f"{rank}. **{row.canonical_name}** — {row.publication_count} publications"]
    else:
        parts = [f"{rank}. **{row.canonical_name}**"]
    if row.example_titles:
        quoted = "; ".join(f'"{title}"' for title in row.example_titles)
        parts.append(f"examples: {quoted}")
    if citations:
        parts.append(f"supporting documents: {citations}")
    return " — ".join(parts)


def format_topic_ranked_lines(
    rows: list[TopicRankRow],
    *,
    include_publication_count: bool = True,
) -> list[str]:
    """Format all ranked topic rows with 1-based list numbering."""
    return [
        format_topic_ranked_line(
            i + 1,
            row,
            include_publication_count=include_publication_count,
        )
        for i, row in enumerate(rows)
    ]


def titles_by_doc_index_from_inputs(
    publications: list[PublicationTopicInput],
) -> dict[int, str]:
    """Map 1-based document indices to publication titles for ranked-line examples."""
    return {
        pub.doc_index: pub.title
        for pub in publications
        if pub.title and pub.title.strip()
    }


def collect_supporting_doc_indices(rows: list[TopicRankRow]) -> list[int]:
    """Return the sorted union of 1-based doc indices cited across ranked topic rows."""
    seen: set[int] = set()
    ordered: list[int] = []
    for row in rows:
        for doc_index in row.supporting_doc_indices:
            if doc_index not in seen:
                seen.add(doc_index)
                ordered.append(doc_index)
    return sorted(ordered)


def remap_topic_rank_rows(
    rows: list[TopicRankRow],
    old_to_new: dict[int, int],
) -> list[TopicRankRow]:
    """Remap citation indices so pre-ranked lines match the final evidence numbering."""
    remapped: list[TopicRankRow] = []
    for row in rows:
        new_indices: list[int] = []
        for doc_index in row.supporting_doc_indices:
            mapped = old_to_new.get(doc_index)
            if mapped is not None and mapped not in new_indices:
                new_indices.append(mapped)
        remapped.append(
            TopicRankRow(
                canonical_name=row.canonical_name,
                publication_count=row.publication_count,
                supporting_doc_indices=new_indices,
                example_titles=row.example_titles,
            )
        )
    return remapped


def build_evidence_index_map(selected_doc_indices: list[int]) -> dict[int, int]:
    """Map mining-pool doc indices to 1-based positions in the evidence list."""
    return {old_index: new_index for new_index, old_index in enumerate(selected_doc_indices, start=1)}


def wrap_precomputed_research_areas_section(lines: list[str]) -> str:
    """Wrap ranked topic lines as a synthesis-pipeline context section for layman/CV."""
    if not lines:
        return ""
    body = "\n".join(lines)
    return (
        "Pre-computed research areas (use these theme names and order when they are "
        "supported by the Document blocks; do not state publication counts):\n"
        f"{body}"
    )
