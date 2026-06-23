# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``app.services.pipeline_instrumentation``."""

from app.services.pipeline_instrumentation import (
    record_debug,
    record_timing,
    reset_debug_sink,
    set_debug_sink,
)


def test_record_timing_appends_to_sink_timings():
    sink: dict = {}
    token = set_debug_sink(sink)
    try:
        record_timing("embed_ms", 12.3456)
        record_timing("vector_search_ms", 1.0)
    finally:
        reset_debug_sink(token)
    assert sink["timings"]["embed_ms"] == 12.3
    assert sink["timings"]["vector_search_ms"] == 1.0


def test_record_timing_noop_without_sink():
    record_timing("orphan_ms", 99.0)


def test_record_debug_writes_when_sink_active():
    sink: dict = {}
    token = set_debug_sink(sink)
    try:
        record_debug("flag", True)
    finally:
        reset_debug_sink(token)
    assert sink["flag"] is True
