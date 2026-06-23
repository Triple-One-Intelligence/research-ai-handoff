# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Top collaborators / coauthors pipeline (ranked list).

Implements section 2 "Top samenwerkers / coauteurs (ranked)": D1 → D7/D8 →
format → D9 → D10 → E1 → F1(ranked) → F2 → F3.
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.pipelines.ranked_graph_list_pipeline import (
    RankedGraphListPipeline,
    RankedLinesPayload,
)
from app.pipelines.steps.d_budget import (
    FetchRankedCoauthorsForPerson,
    FetchRankedExternalCollaboratorsForOrganization,
    format_ranked_person_lines,
    trim_ranked_rows_for_llm_context,
)
from app.prompts import LABELS, PipelineName
from app.schemas.ai import PipelineRequest


class TopCollaboratorsPipeline(RankedGraphListPipeline):
    """Ranked list of external collaborators for both people and organisations."""

    name: ClassVar[PipelineName] = PipelineName.topCollaborators

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Person vs organisation uses different Neo4j ranked queries.
        self.fetch_person_coauthors = FetchRankedCoauthorsForPerson(connections)
        self.fetch_org_external = FetchRankedExternalCollaboratorsForOrganization(connections)

    async def _build_ranked_payload(self, req: PipelineRequest, *, pool: int) -> RankedLinesPayload:
        # Both entity types share the same collaborator line shape and sharedPubs trim key.
        if req.entity.type == "person":
            rows = await self.fetch_person_coauthors.run(person_id=req.entity.id, limit=pool)
            label = LABELS.section_collaborators_ranked
            fallback = LABELS.fallback_no_collaborators
        else:
            rows = await self.fetch_org_external.run(organization_id=req.entity.id, limit=pool)
            label = LABELS.section_external_collabs_ranked
            fallback = LABELS.fallback_no_external_collabs
        rows = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=pool)
        lines = format_ranked_person_lines(rows, "sharedPubs", "shared publications")
        return RankedLinesPayload(lines=lines, section_label=label, fallback=fallback)
