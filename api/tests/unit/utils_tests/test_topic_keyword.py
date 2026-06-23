# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for topic keyword normalization used by the topic-experts pipeline."""

from app.pipelines.constants import MAX_TOPIC_KEYWORD_CHARS
from app.utils.topic_keyword import preprocess_topic_keyword


def test_preprocess_collapses_whitespace_and_strips_bullets():
    assert preprocess_topic_keyword("  •  quantum   computing  ") == "quantum computing"


def test_preprocess_truncates_long_input_on_word_boundary():
    long = "word " * 200
    out = preprocess_topic_keyword(long)
    assert len(out) <= MAX_TOPIC_KEYWORD_CHARS
    assert "word" in out
