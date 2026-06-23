# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for evidence_sources helpers."""

from __future__ import annotations

from app.pipelines.evidence_sources import source_dict_rows_from_vector_hits
from app.pipelines.models import SimilarPublication


def test_source_dict_rows_from_vector_hits_maps_fields():
    hits = [
        SimilarPublication(
            doi="10.1/z",
            title="Z",
            year=2021,
            category="article",
            abstract="abs",
            score=0.42,
        )
    ]
    rows = source_dict_rows_from_vector_hits(hits)
    assert rows == [
        {
            "doi": "10.1/z",
            "title": "Z",
            "year": 2021,
            "category": "article",
            "abstract_present": True,
            "score": 0.42,
        }
    ]
