# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared types for pipeline steps and full pipelines.

A step is one small job in the chain (for example: load publications, pick how
to retrieve evidence, fit text to a token budget). Step codes like A1, C1, F3
match the design document ``docs/pipeline-stappen-en-pipelines.md``.

A pipeline wires several steps together. It turns a ``PipelineRequest`` into a
streaming HTTP response (Server-Sent Events) with the answer and optional extra
frames (sources, debug). The HTTP entry point is ``app/routers/pipeline.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum, auto
from typing import ClassVar, Literal

from fastapi.responses import StreamingResponse

from app.prompts import PipelineName
from app.schemas.ai import PipelineRequest

# How the model should answer: long narrative with citations, or a short ranked list.
PipelineKind = Literal["synthesis", "ranked_list"]


class RetrievalStrategy(StrEnum):
    """Labels how we chose which publications (or lists) feed the prompt.

    Most values come from step C1 (``DecideRetrievalStrategy`` in
    ``c_retrieval.py``): they record whether we used the graph only, vector search,
    HyDE, a topic filter, or a fallback when vector search found nothing.

    ``graph_ranked`` is only for ranked-list pipelines: there is no publication
    retrieval step, but we still log a strategy name for the debug panel.
    """

    graph_first = auto()
    vector_hyde = auto()
    vector_hyde_topic = auto()
    vector_topic = auto()
    graph_recent = auto()
    vector_topic_fallback_graph = auto()
    graph_ranked = auto()
    topic_mined = auto()


@dataclass
class PipelineRunState:
    """Mutable bag of data for one HTTP pipeline request.

    Steps fill this object while they run. ``BasePipeline`` then reads it to
    attach ``sources`` (numbered references), optional ``debug`` metadata, and
    ``entity_mentions`` (clickable people) to the streamed response.
    """

    # Start time of the request (seconds); used only to show durations in debug output.
    request_start: float | None = None
    # Key/value debug info (retrieval mode, HyDE flag, timings, etc.) for the debug SSE frame.
    debug: dict = field(default_factory=dict)
    # One dict per ``Document [1]``, ``Document [2]``, … in the user prompt; drives the sources panel.
    sources: list[dict] = field(default_factory=list)
    # Optional rows ``{id, type, label}`` so the UI can turn names in the text into profile links.
    entity_mentions: list[dict[str, str]] = field(default_factory=list)


class PipelineStep(ABC):
    """One unit of work in a pipeline (always asynchronous ``run``).

    Subclasses implement ``run`` with the inputs and outputs described in the
    design doc. Set ``code`` (short id, e.g. ``"A1"``) and ``name`` (readable id)
    on each subclass so logs and tests can refer to the same labels as the doc.
    """

    code: ClassVar[str] = ""
    name: ClassVar[str] = ""

    @abstractmethod
    async def run(self, *args, **kwargs):
        """Execute the step. Subclass overrides type the args explicitly."""
        raise NotImplementedError


class SyncPipelineStep(PipelineStep):
    """Step that does quick CPU-only work (no waiting on I/O).

    Implement ``_run`` as a normal function; the async ``run`` method just calls
    it. That keeps the same async interface as database-backed steps without
    paying for an extra thread when the work is trivial (formatting, token math).
    """

    @abstractmethod
    def _run(self, *args, **kwargs):
        raise NotImplementedError

    async def run(self, *args, **kwargs):
        # Pure-Python wrapper: keeps the async surface uniform across steps
        # without spawning a thread for trivial work.
        return self._run(*args, **kwargs)


class Pipeline(ABC):
    """One end-to-end product flow (layman summary, recent list, top orgs, …).

    Subclasses create step objects in ``__init__`` and build the user message in
    ``build_user_prompt``. The default ``run`` builds that message, then runs the
    LLM stack: pick system prompt (F1), pick model options (F2), stream the reply (F3).
    """

    name: ClassVar[PipelineName]
    kind: ClassVar[PipelineKind]

    async def run(self, req: PipelineRequest, state: PipelineRunState) -> StreamingResponse:
        """Build prompt and return the streaming response.

        Subclasses normally do not override `run`; they override
        `build_user_prompt` and let this base method handle the F1/F2/F3
        plumbing. Pipelines that need to inject `initial_event` payloads other
        than the default debug map should override this method.
        """
        user_prompt = await self.build_user_prompt(req, state)
        return await self._stream(req, user_prompt, state)

    @abstractmethod
    async def build_user_prompt(self, req: PipelineRequest, state: PipelineRunState) -> str:
        """Produce the full text of the LLM user message for this pipeline."""
        raise NotImplementedError

    @abstractmethod
    async def _stream(
        self,
        req: PipelineRequest,
        user_prompt: str,
        state: PipelineRunState,
    ) -> StreamingResponse:
        """Apply F1+F2+F3 and return the SSE StreamingResponse.

        Pipelines may override this to attach pipeline-specific
        `initial_event`/`sources_event` payloads beyond what the base helper
        provides; the canonical implementation lives in
        `pipelines.pipelines.base_pipeline.BasePipeline._stream`.
        """
        raise NotImplementedError
