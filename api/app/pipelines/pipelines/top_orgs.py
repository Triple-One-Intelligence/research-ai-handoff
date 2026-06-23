# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Top collaborating organisations pipeline (ranked list).

Implements section 2 "Top samenwerkende organisaties (ranked)": D1 → D5/D6 →
format → D9 → D10 → E1 → F1(ranked) → F2 → F3.
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.pipelines.ranked_graph_list_pipeline import (
    RankedGraphListPipeline,
    RankedLinesPayload,
)
from app.pipelines.steps.d_budget import (
    FetchRankedCollaboratingOrganizationsForPerson,
    FetchRankedRelatedOrganizationsForOrganization,
    format_ranked_org_lines,
    trim_ranked_rows_for_llm_context,
)
from app.prompts import LABELS, PipelineName
from app.schemas.ai import PipelineRequest


class TopOrganizationsPipeline(RankedGraphListPipeline):
    """Ranked list of organisations linked to the entity."""

    name: ClassVar[PipelineName] = PipelineName.topOrganizations

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        self.fetch_person_collab_orgs = FetchRankedCollaboratingOrganizationsForPerson(connections)
        self.fetch_org_related_orgs = FetchRankedRelatedOrganizationsForOrganization(connections)

    async def _build_ranked_payload(self, req: PipelineRequest, *, pool: int) -> RankedLinesPayload:
        # Person → orgs co-published with; organisation → related orgs sharing members.
        if req.entity.type == "person":
            rows = await self.fetch_person_collab_orgs.run(person_id=req.entity.id, limit=pool)
            rows = trim_ranked_rows_for_llm_context(rows, "sharedPubs", max_rows=pool)
            lines = format_ranked_org_lines(rows, "sharedPubs", "shared publications")
            label = LABELS.section_collab_orgs_ranked
            fallback = LABELS.fallback_no_collab_orgs
        else:
            rows = await self.fetch_org_related_orgs.run(organization_id=req.entity.id, limit=pool)
            rows = trim_ranked_rows_for_llm_context(rows, "sharedMembers", max_rows=pool)
            lines = format_ranked_org_lines(rows, "sharedMembers", "shared members")
            label = LABELS.section_related_orgs_ranked
            fallback = LABELS.fallback_no_related_orgs
        return RankedLinesPayload(lines=lines, section_label=label, fallback=fallback)
