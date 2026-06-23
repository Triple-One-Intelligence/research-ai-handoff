# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``app.repositories.cypher.load``."""

import pytest

from app.repositories.cypher import load


def test_load_valid_file():
    text = load("person_similar_publications.cypher")
    assert "CALL db.index.vector.queryNodes" in text


def test_load_rejects_path_traversal():
    with pytest.raises(ValueError, match="Invalid cypher"):
        load("../secrets.cypher")
