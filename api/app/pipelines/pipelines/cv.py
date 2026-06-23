# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""NWO-style CV pipeline.

Section 2 of the doc says: "Zelfde keten als Layman" with one product rule —
the instruction asks for Markdown sections (research areas, publications, …).
We inherit `LaymanSummaryPipeline` wholesale, including its topic-aware
G1-filtered evidence path, and only override the class-level `name` so the
CV-specific entry in `PIPELINE_PROMPTS` is picked up by `_base_instruction`.

Topic handling: when the user supplies a topic via the optional topic input
in the frontend, the inherited layman pipeline runs the G1 vector filter
over the entity's publications and appends the E2 hint clause, so the CV
contains only on-topic publications. When no topic is supplied the existing graph_first behaviour is preserved for
small publication sets; larger sets use T1/T2-mined evidence (see layman pipeline).
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.pipelines.layman import LaymanSummaryPipeline
from app.prompts import PipelineName


class NwoCvPipeline(LaymanSummaryPipeline):
    """CV pipeline reusing the layman body unchanged.

    The base class reads its instruction text from `PIPELINE_PROMPTS[self.name]`
    so swapping `name` is enough to redirect the prompt text without touching
    the orchestration code. Topic handling is inherited from layman, so a
    user-supplied topic vector-filters the publication set the same way it
    does for the layman summary.
    """

    name: ClassVar[PipelineName] = PipelineName.cv
