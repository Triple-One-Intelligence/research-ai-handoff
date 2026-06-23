# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Unit tests for deterministic topic-mining helpers."""

from __future__ import annotations

from app.schemas.entities import Publication
from app.utils.topic_mining import (
    PublicationTopicInput,
    TopicRankRow,
    build_evidence_index_map,
    build_topic_rank_rows,
    canonicalize_topic_labels,
    citation_set_jaccard,
    collect_supporting_doc_indices,
    cosine_similarity,
    format_topic_ranked_lines,
    parse_topic_extraction_json,
    remap_topic_rank_rows,
    sample_publications_stratified_by_year,
    select_diverse_topic_rows,
    split_publication_batches,
)


def _vec(*values: float) -> list[float]:
    return list(values)


class TestSamplePublicationsStratifiedByYear:
    def test_returns_input_when_under_limit(self):
        publications = [
            Publication(doi=f"10.1/{i}", title=f"P{i}", year=2020 + i)
            for i in range(3)
        ]
        sampled, debug = sample_publications_stratified_by_year(
            publications,
            limit=5,
            year_buckets=3,
        )
        assert sampled == publications
        assert debug["topic_mining_sampled"] is False
        assert debug["topic_mining_sample_pool_count"] == 3

    def test_stratifies_across_year_buckets(self):
        publications = [
            Publication(doi="10.1/new", title="Recent", year=2024),
            Publication(doi="10.1/mid", title="Middle", year=2018),
            Publication(doi="10.1/old", title="Older", year=2012),
            Publication(doi="10.1/ancient", title="Ancient", year=2006),
        ]
        sampled, debug = sample_publications_stratified_by_year(
            publications,
            limit=3,
            year_buckets=3,
        )
        assert len(sampled) == 3
        assert debug["topic_mining_sampled"] is True
        assert debug["topic_mining_original_pool_count"] == 4
        years = {publication.year for publication in sampled}
        assert len(years) >= 2

    def test_preserves_year_desc_order(self):
        publications = [
            Publication(doi=f"10.1/{year}", title=f"P{year}", year=year)
            for year in range(2024, 2009, -1)
        ]
        sampled, _debug = sample_publications_stratified_by_year(
            publications,
            limit=5,
            year_buckets=5,
        )
        years = [publication.year for publication in sampled]
        assert years == sorted(years, reverse=True)


class TestEvidenceSelectionHelpers:
    def test_collect_supporting_doc_indices_unions_and_sorts(self):
        rows = [
            TopicRankRow("biology", 2, [3, 1], ["C", "A"]),
            TopicRankRow("physics", 1, [2, 3], ["B"]),
        ]
        assert collect_supporting_doc_indices(rows) == [1, 2, 3]

    def test_remap_topic_rank_rows_renumbers_citations(self):
        rows = [
            TopicRankRow("biology", 2, [3, 7], ["C", "G"]),
            TopicRankRow("physics", 1, [7], ["G"]),
        ]
        index_map = build_evidence_index_map([3, 7])
        remapped = remap_topic_rank_rows(rows, index_map)
        assert remapped[0].supporting_doc_indices == [1, 2]
        assert remapped[1].supporting_doc_indices == [2]
        lines = format_topic_ranked_lines(remapped)
        assert "[1][2]" in lines[0]
        assert "[2]" in lines[1]


class TestCosineSimilarity:
    def test_identical_vectors_score_one(self):
        assert cosine_similarity(_vec(1.0, 0.0), _vec(1.0, 0.0)) == 1.0

    def test_orthogonal_vectors_score_zero(self):
        assert cosine_similarity(_vec(1.0, 0.0), _vec(0.0, 1.0)) == 0.0


class TestParseTopicExtractionJson:
    def test_parses_plain_json_array(self):
        raw = '[{"doc": 1, "topics": ["machine learning"]}, {"doc": 2, "topics": []}]'
        assert parse_topic_extraction_json(raw) == [(1, ["machine learning"]), (2, [])]

    def test_strips_markdown_fence(self):
        raw = '```json\n[{"doc": 3, "topics": ["nlp"]}]\n```'
        assert parse_topic_extraction_json(raw) == [(3, ["nlp"])]

    def test_invalid_json_returns_empty(self):
        assert parse_topic_extraction_json("not json") == []


class TestCanonicalizeTopicLabels:
    def test_merges_similar_labels(self):
        embeddings = {
            "machine learning": _vec(1.0, 0.0),
            "ml": _vec(0.99, 0.01),
            "biology": _vec(0.0, 1.0),
        }
        mapping = canonicalize_topic_labels(
            ["machine learning", "ml", "machine learning", "biology"],
            embeddings,
            similarity_threshold=0.9,
        )
        assert mapping["ml"] == mapping["machine learning"]
        assert mapping["biology"] == "biology"

    def test_transitive_embedding_merge(self):
        """A~B and B~C must collapse into one cluster even when A not ~ C directly."""
        embeddings = {
            "topic a": _vec(1.0, 0.0, 0.0),
            "topic b": _vec(0.99, 0.01, 0.0),
            "topic c": _vec(0.98, 0.02, 0.0),
        }
        mapping = canonicalize_topic_labels(
            ["topic a", "topic b", "topic c"],
            embeddings,
            similarity_threshold=0.95,
        )
        assert mapping["topic a"] == mapping["topic b"] == mapping["topic c"]

    def test_lexical_merge_for_title_fragment_variants(self):
        """Scope-word fragments sharing one content token should merge without embeddings."""
        mapping = canonicalize_topic_labels(
            [
                "burden of disease",
                "global burden",
                "national burden",
                "regional burden",
            ],
            {},
            similarity_threshold=0.99,
            lexical_overlap_threshold=0.5,
        )
        canonical = mapping["burden of disease"]
        assert mapping["global burden"] == canonical
        assert mapping["national burden"] == canonical
        assert mapping["regional burden"] == canonical

    def test_tie_breaks_canonical_name_alphabetically(self):
        embeddings = {
            "alpha topic": _vec(1.0, 0.0),
            "beta topic": _vec(1.0, 0.0),
        }
        mapping = canonicalize_topic_labels(
            ["alpha topic", "beta topic"],
            embeddings,
            similarity_threshold=0.5,
        )
        assert mapping["alpha topic"] == "alpha topic"
        assert mapping["beta topic"] == "alpha topic"


class TestBuildTopicRankRows:
    def test_ranks_by_publication_count_then_name(self):
        extractions = [
            (1, ["biology"]),
            (2, ["biology"]),
            (3, ["chemistry"]),
            (4, ["astronomy"]),
        ]
        mapping = {
            "biology": "biology",
            "chemistry": "chemistry",
            "astronomy": "astronomy",
        }
        rows, _skipped = build_topic_rank_rows(
            extractions,
            mapping,
            top_n=5,
            max_citations=3,
        )
        assert [row.canonical_name for row in rows] == ["biology", "astronomy", "chemistry"]
        assert rows[0].publication_count == 2
        assert rows[0].supporting_doc_indices == [1, 2]

    def test_limits_to_top_n(self):
        extractions = [(i, [f"topic {i}"]) for i in range(1, 8)]
        mapping = {f"topic {i}": f"topic {i}" for i in range(1, 8)}
        rows, _skipped = build_topic_rank_rows(extractions, mapping, top_n=3, max_citations=2)
        assert len(rows) == 3


class TestFormattingAndBatches:
    def test_split_publication_batches(self):
        pubs = [
            PublicationTopicInput(doc_index=i, title=f"T{i}", abstract="")
            for i in range(1, 6)
        ]
        batches = split_publication_batches(pubs, batch_size=2)
        assert len(batches) == 3
        assert batches[0][0].doc_index == 1

    def test_format_topic_ranked_lines(self):
        extractions = [(1, ["biology"]), (2, ["biology"])]
        mapping = {"biology": "biology"}
        rows, _skipped = build_topic_rank_rows(
            extractions,
            mapping,
            top_n=5,
            max_citations=5,
            titles_by_doc_index={1: "Cell paper", 2: "Gene paper"},
        )
        lines = format_topic_ranked_lines(rows)
        assert lines[0].startswith("1. **biology** — 2 publications")
        assert 'examples: "Cell paper"' in lines[0]
        assert "[1][2]" in lines[0]

    def test_format_topic_ranked_lines_omits_counts_for_user_facing_output(self):
        extractions = [(1, ["biology"]), (2, ["biology"])]
        mapping = {"biology": "biology"}
        rows, _skipped = build_topic_rank_rows(
            extractions,
            mapping,
            top_n=5,
            max_citations=5,
            titles_by_doc_index={1: "Cell paper", 2: "Gene paper"},
        )
        lines = format_topic_ranked_lines(rows, include_publication_count=False)
        assert lines[0].startswith("1. **biology**")
        assert "publications" not in lines[0]
        assert "[1][2]" in lines[0]

    def test_min_publication_count_filters_singleton_topics(self):
        extractions = [(1, ["biology"]), (2, ["biology"]), (3, ["chemistry"])]
        mapping = {"biology": "biology", "chemistry": "chemistry"}
        rows, _skipped = build_topic_rank_rows(
            extractions,
            mapping,
            top_n=5,
            max_citations=5,
            min_publication_count=2,
        )
        assert [row.canonical_name for row in rows] == ["biology"]

    def test_diversity_filter_skips_citation_overlapping_topics(self):
        """Near-duplicate ranked rows sharing citations collapse to one slot in top-N."""
        rows = [
            TopicRankRow("burden of disease", 4, [43, 44, 45, 84], ["A"]),
            TopicRankRow("global burden", 3, [43, 44, 45], ["B"]),
            TopicRankRow("national burden", 3, [43, 44, 45], ["C"]),
            TopicRankRow("regional burden", 3, [43, 44, 45], ["D"]),
            TopicRankRow("type 2 diabetes", 3, [57, 60, 90], ["E"]),
        ]
        selected, skipped = select_diverse_topic_rows(
            rows,
            top_n=5,
            citation_overlap_threshold=0.5,
        )
        assert [row.canonical_name for row in selected] == [
            "burden of disease",
            "type 2 diabetes",
        ]
        assert skipped == 3
        assert citation_set_jaccard([43, 44, 45], [43, 44, 45, 84]) >= 0.5

    def test_full_ranking_pipeline_snapshot_is_deterministic(self):
        """End-to-end T2/T3 helpers on fixed data must return identical lines every run."""
        extractions = [
            (1, ["machine learning"]),
            (2, ["machine learning"]),
            (3, ["natural language processing"]),
            (4, ["biology"]),
            (5, ["biology"]),
        ]
        embeddings = {
            "machine learning": _vec(1.0, 0.0),
            "natural language processing": _vec(0.9, 0.1),
            "biology": _vec(0.0, 1.0),
        }
        mapping = canonicalize_topic_labels(
            [t for _, topics in extractions for t in topics],
            embeddings,
            similarity_threshold=0.82,
        )
        titles = {
            1: "Deep nets for vision",
            2: "Transfer learning survey",
            3: "Transformer parsing",
            4: "Cell cycle regulation",
            5: "CRISPR ethics",
        }
        rows, _skipped = build_topic_rank_rows(
            extractions,
            mapping,
            top_n=5,
            max_citations=3,
            min_publication_count=2,
            titles_by_doc_index=titles,
        )
        lines = format_topic_ranked_lines(rows)
        assert lines == format_topic_ranked_lines(rows)
        assert lines[0].startswith("1. **machine learning** — 3 publications")
