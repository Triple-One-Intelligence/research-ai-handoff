# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""B-series steps (B1a–B3): load small graph slices, then turn them into prompt text.

B1 loads a person's affiliations and top collaborators. B2 loads an organisation's
members and related organisations. B3 turns those rows into labelled bullet lists
for the user message.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.pipelines.base import PipelineStep, SyncPipelineStep
from app.pipelines.models import OrganizationGraphContext, PersonGraphContext
from app.prompts import LABELS, PipelineLabels
from app.repositories.connections import ConnectionsRepository
from app.schemas.connections import (
    DEFAULT_ORGANIZATIONS_SORT,
    DEFAULT_PEOPLE_SORT,
    NameSort,
)
from app.utils.formatters import clean_name, format_organizations


class FetchPersonAffiliations(PipelineStep):
    """B1a — fetchPersonAffiliations.

    Atomic read: returns the organisations a person is affiliated with. No
    collaborator data. Sorting and pagination cursors mirror the public
    connections endpoints so the same Neo4j query can be reused.
    """

    code = "B1a"
    name = "fetchPersonAffiliations"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        person_id: str,
        sort: NameSort = DEFAULT_ORGANIZATIONS_SORT,
        limit: int,
        cursor_name: str | None = None,
        cursor_org_id: str | None = None,
        name_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return organisation rows linked to the person."""
        return await asyncio.to_thread(
            self.connections.get_person_organizations,
            person_id,
            sort=sort,
            limit=limit,
            cursor_name=cursor_name,
            cursor_org_id=cursor_org_id,
            name_filter=name_filter,
        )


class FetchPersonTopCollaborators(PipelineStep):
    """B1b — fetchPersonTopCollaborators.

    Atomic read: top co-authors of a person ranked by shared publications.
    """

    code = "B1b"
    name = "fetchPersonTopCollaborators"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        person_id: str,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Return co-authors ranked by how many publications they share with this person."""
        return await asyncio.to_thread(
            self.connections.get_person_collaborators_ranked,
            person_id,
            limit=limit,
            exclude_categories=exclude_categories,
        )


class FetchPersonProfile(PipelineStep):
    """B1c — fetchPersonProfile.

    Atomic read: the person's enriched profile (departments, affiliation, ORCID
    presence). Reuses the same enrichment fields as the /entity/info card so the
    LLM context and the UI agree. Returns an empty dict pre-enrichment.
    """

    code = "B1c"
    name = "fetchPersonProfile"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(self, *, person_id: str) -> dict[str, Any]:
        """Return the person's enriched profile dict (empty when not yet enriched)."""
        return await asyncio.to_thread(self.connections.get_person_profile, person_id)


class FetchPersonGraphContext(PipelineStep):
    """B1 — composed person context (affiliations + collaborators + profile together).

    Runs B1a, B1b and B1c at the same time, then packs the results into one
    ``PersonGraphContext``. Later steps (B3) only need this single object.
    """

    code = "B1"
    name = "fetchPersonGraphContext"

    def __init__(
        self,
        affiliations: FetchPersonAffiliations,
        collaborators: FetchPersonTopCollaborators,
        profile: FetchPersonProfile | None = None,
    ):
        self.affiliations = affiliations
        self.collaborators = collaborators
        # Optional so existing constructions (and tests) that pass only the first two
        # steps keep working; when omitted the profile section is simply never rendered.
        self.profile = profile

    async def run(
        self,
        *,
        person_id: str,
        affiliations_limit: int,
        collaborators_limit: int,
    ) -> PersonGraphContext:
        """Fetch affiliations, collaborators and profile in parallel and return a PersonGraphContext.

        Args:
            person_id: The person-root node value to query.
            affiliations_limit: Maximum number of affiliation rows to fetch.
            collaborators_limit: Maximum number of collaborator rows to fetch.

        Returns:
            PersonGraphContext with affiliation rows, collaborator rows, and the
            enriched profile populated (profile is an empty dict when unavailable).
        """
        tasks = [
            self.affiliations.run(person_id=person_id, limit=affiliations_limit),
            self.collaborators.run(person_id=person_id, limit=collaborators_limit),
        ]
        if self.profile is not None:
            tasks.append(self.profile.run(person_id=person_id))
        results = await asyncio.gather(*tasks)
        affiliations_rows, collaborators_rows = results[0], results[1]
        profile = results[2] if self.profile is not None else {}
        return PersonGraphContext(
            affiliations_rows=affiliations_rows,
            collaborators_rows=collaborators_rows,
            profile=profile,
        )


class FetchOrganizationMembers(PipelineStep):
    """B2a — list people who belong to this organisation.

    Same ordering and cursor fields as the public API for organisation members,
    so we reuse the same Neo4j query as the rest of the app.
    """

    code = "B2a"
    name = "fetchOrganizationMembers"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        organization_id: str,
        sort: NameSort = DEFAULT_PEOPLE_SORT,
        limit: int,
        cursor_name: str | None = None,
        cursor_author_id: str | None = None,
        name_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return member rows for the organisation (names + ids for the prompt)."""
        return await asyncio.to_thread(
            self.connections.get_org_members,
            organization_id,
            sort=sort,
            limit=limit,
            cursor_name=cursor_name,
            cursor_author_id=cursor_author_id,
            name_filter=name_filter,
        )


class FetchOrganizationRelatedOrganizations(PipelineStep):
    """B2b — fetchOrganizationRelatedOrganizations.

    Ranked by `sharedMembers`. The Cypher behind this is the same one the
    legacy `top_organizations_context` used; the limit acts as the ranked pool size.
    """

    code = "B2b"
    name = "fetchOrganizationRelatedOrganizations"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(self, *, organization_id: str, limit: int) -> list[dict[str, Any]]:
        """Return other organisations ranked by how many members they share with this one."""
        return await asyncio.to_thread(
            self.connections.get_org_related_orgs_ranked,
            organization_id,
            limit=limit,
        )


class FetchOrganizationGraphContext(PipelineStep):
    """B2 — composed organisation context (members + related orgs together).

    Runs B2a and B2b in parallel, then returns one ``OrganizationGraphContext``.
    """

    code = "B2"
    name = "fetchOrganizationGraphContext"

    def __init__(
        self,
        members: FetchOrganizationMembers,
        related: FetchOrganizationRelatedOrganizations,
    ):
        self.members = members
        self.related = related

    async def run(
        self,
        *,
        organization_id: str,
        members_limit: int,
        related_orgs_limit: int,
    ) -> OrganizationGraphContext:
        members_rows, related_orgs_rows = await asyncio.gather(
            self.members.run(organization_id=organization_id, limit=members_limit),
            self.related.run(organization_id=organization_id, limit=related_orgs_limit),
        )
        return OrganizationGraphContext(
            members_rows=members_rows,
            related_orgs_rows=related_orgs_rows,
        )


class RenderGraphContextSections(SyncPipelineStep):
    """B3 — renderGraphContextSections.

    Pure formatter: receives either context type and emits a list of
    ``"<label>\\n  - <item>\\n  - <item>"`` strings ready to be slotted into
    the user prompt. The header labels come from `app.prompts.LABELS` so the
    full prompt-string surface stays in one module.
    """

    code = "B3"
    name = "renderGraphContextSections"

    def __init__(self, labels: PipelineLabels = LABELS):
        # Allow tests to inject custom labels (e.g. localised) without
        # monkey-patching `app.prompts.LABELS`.
        self.labels = labels

    def _run(self, graph_context: PersonGraphContext | OrganizationGraphContext) -> list[str]:
        if isinstance(graph_context, PersonGraphContext):
            return self._render_person(graph_context)
        if isinstance(graph_context, OrganizationGraphContext):
            return self._render_organization(graph_context)
        raise TypeError(f"Unsupported graph context type: {type(graph_context).__name__}")

    def _render_person(self, ctx: PersonGraphContext) -> list[str]:
        sections: list[str] = []
        # Enriched profile first: a compact "who is this researcher" block (affiliation +
        # department/field) so the model grounds its answer in the person's actual unit and
        # institution, not just inferred from publication titles. Skipped entirely when the
        # person is not yet enriched (empty profile), so a pre-enrichment graph is unaffected.
        profile_section = self._render_person_profile(ctx.profile)
        if profile_section:
            sections.append(profile_section)
        if ctx.affiliations_rows:
            # Reuse `format_organizations` so the display name and ID fields match the legacy output exactly.
            affiliations = format_organizations(ctx.affiliations_rows)
            bullets = "\n".join(f"  - {org.name}" for org in affiliations if org.name)
            if bullets:
                sections.append(self.labels.section_affiliations + "\n" + bullets)
        if ctx.collaborators_rows:
            bullets = "\n".join(
                f"  - {clean_name(row.get('rawName'))} ({row['sharedPubs']} shared publications)"
                for row in ctx.collaborators_rows
                if row.get("rawName")
            )
            if bullets:
                sections.append(self.labels.section_top_collaborators + "\n" + bullets)
        return sections

    def _render_person_profile(self, profile: dict[str, Any]) -> str:
        """Render the enriched person profile into a labelled bullet block, or "" if empty.

        Affiliation resolution mirrors the /entity/info endpoint: UU persons (found in Pure)
        show the institution name, non-UU persons show the OpenAlex-confirmed organisation.
        Departments are listed only for UU persons that have them. Returns an empty string
        when nothing useful is known, so the caller appends no section.

        Args:
            profile: Dict from ``ConnectionsRepository.get_person_profile`` (may be empty).

        Returns:
            A "<label>\\n  - Affiliation: …\\n  - Department(s): …" block, or "".
        """
        if not profile:
            return ""
        bullets: list[str] = []
        is_uu = bool(profile.get("is_uu"))
        departments = [d for d in (profile.get("departments") or []) if d and d.strip()]
        affiliation = self.labels.profile_uu_name if is_uu else (profile.get("external_organization") or "")
        if affiliation:
            bullets.append(f"  - {self.labels.profile_affiliation}: {affiliation}")
        if departments:
            bullets.append(f"  - {self.labels.profile_departments}: {', '.join(departments)}")
        if not bullets:
            return ""
        return self.labels.section_person_profile + "\n" + "\n".join(bullets)

    def _render_organization(self, ctx: OrganizationGraphContext) -> list[str]:
        sections: list[str] = []
        if ctx.members_rows:
            bullets = "\n".join(
                f"  - {clean_name(row.get('rawName'))}"
                for row in ctx.members_rows
                if row.get("rawName")
            )
            if bullets:
                sections.append(self.labels.section_members + "\n" + bullets)
        if ctx.related_orgs_rows:
            bullets = "\n".join(
                f"  - {row['name']} ({row['sharedMembers']} shared members)"
                for row in ctx.related_orgs_rows
                if row.get("name")
            )
            if bullets:
                sections.append(self.labels.section_related_orgs + "\n" + bullets)
        return sections
