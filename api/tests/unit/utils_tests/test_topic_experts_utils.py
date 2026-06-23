# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for topic-experts aggregation helpers."""

from app.utils.topic_experts import (
    aggregate_topic_experts_for_payload,
    build_topic_experts_prose_stream,
    escape_markdown_inline,
    prioritize_context_org_affiliations,
)


def test_prioritize_context_org_affiliations():
    affs = [
        {"organization_id": "b", "name": "B"},
        {"organization_id": "ctx", "name": "Home"},
    ]
    ordered = prioritize_context_org_affiliations(affs, "ctx")
    assert ordered[0]["organization_id"] == "ctx"


def test_aggregate_topic_experts_ranking_and_evidence_cap():
    edges = [
        {"author_id": "a1", "doi": "10.1/a", "score": 0.9, "title": "T1"},
        {"author_id": "a1", "doi": "10.1/b", "score": 0.5, "title": "T2"},
        {"author_id": "a2", "doi": "10.1/c", "score": 0.95, "title": "T3"},
    ]
    names = {"a1": "Alice", "a2": "Bob"}
    affs = {"a1": [{"organization_id": "o1", "name": "Org1"}]}
    experts = aggregate_topic_experts_for_payload(
        edges,
        names,
        affs,
        max_experts=10,
        max_evidence=1,
        context_organization_id="o1",
    )
    assert len(experts) == 2
    assert experts[0]["author_id"] == "a2"
    assert len(experts[0]["evidence"]) == 1


def test_escape_markdown_inline_escapes_special_chars():
    assert escape_markdown_inline("a[b]*c") == r"a\[b\]\*c"


def test_build_topic_experts_prose_stream_dedupes_doi_across_experts():
    experts = [
        {
            "author_id": "p1",
            "name": "Alice",
            "evidence": [{"doi": "10.1/shared", "title": "Shared paper"}],
        },
        {
            "author_id": "p2",
            "name": "Bob",
            "evidence": [
                {"doi": "10.1/shared", "title": "Shared paper"},
                {"doi": "10.1/other", "title": "Other"},
            ],
        },
    ]
    sources, mentions, body = build_topic_experts_prose_stream(
        experts,
        keyword="ml",
        language="en",
    )
    assert len(sources) == 2
    assert {s["n"] for s in sources} == {1, 2}
    assert body.count("[1]") == 2
    assert body.count("[2]") == 1
    assert len(mentions) == 2
    assert mentions[0]["id"] == "p1"
    assert mentions[1]["id"] == "p2"
