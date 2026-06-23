# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)


"""Shared debug dict for pipeline runs: router sets the sink, AIService writes
timings and fields without importing the pipeline. AIServiceDep lives here to
avoid circular imports with dependencies.py.
"""

from __future__ import annotations

import contextvars
from typing import Annotated

from fastapi import Depends

from app.services.ai import AIService

# ---------------------------------------------------------------------------
# Per-request debug sink (ContextVar)
# ---------------------------------------------------------------------------

# Populated by the pipeline router around each ``Pipeline.run`` so ``AIService`` can
# merge embed / vector / HyDE diagnostics into the same dict as step-level keys.
_debug_sink: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "pipeline_debug_sink", default=None
)


def set_debug_sink(sink: dict | None) -> contextvars.Token:
    """Bind ``sink`` as the active debug dict for the current async context."""
    return _debug_sink.set(sink)


def reset_debug_sink(token: contextvars.Token) -> None:
    """Restore the previous debug sink after ``set_debug_sink``."""
    _debug_sink.reset(token)


def _dbg(key: str, value) -> None:
    """Write ``value`` under ``key`` when a sink is active; no-op otherwise."""
    sink = _debug_sink.get()
    if sink is not None:
        sink[key] = value


# Public alias so other services can record diagnostics without importing ``_dbg``.
record_debug = _dbg


def record_timing(key: str, elapsed_ms: float) -> None:
    """Append a named duration (ms) into the sink's ``timings`` bucket for the DebugPanel."""
    sink = _debug_sink.get()
    if sink is None:
        return
    timings = sink.setdefault("timings", {})
    timings[key] = round(float(elapsed_ms), 1)


# ---------------------------------------------------------------------------
# FastAPI dependency alias (kept here to break import cycles)
# ---------------------------------------------------------------------------

AIServiceDep = Annotated[AIService, Depends()]
