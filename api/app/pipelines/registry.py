# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Registry: map each ``PipelineName`` to the class instance that runs it.

Imports happen inside ``build_registry`` so simply importing this file does not
load every step implementation. In production, ``main`` may build the dict once
and store it on ``app.state.pipeline_registry``; tests often build a fresh dict
so dependency overrides apply.
"""

from __future__ import annotations

from typing import Callable

from app.prompts import PipelineName
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository
from app.services.ai import AIService

from app.pipelines.base import Pipeline


# A single pipeline factory: given the shared repos + AI service it returns a
# concrete Pipeline instance. Storing factories rather than instances lets tests
# substitute stubs without globals and keeps per-request state isolated.
PipelineFactory = Callable[[ConnectionsRepository, PublicationsRepository, AIService], Pipeline]


def build_registry(
    connections: ConnectionsRepository,
    publications: PublicationsRepository,
    ai: AIService,
) -> dict[PipelineName, Pipeline]:
    """Build a mapping of pipeline ids to runnable ``Pipeline`` instances.

    Callers pass the same ``ConnectionsRepository``, ``PublicationsRepository``,
    and ``AIService`` the router resolves from FastAPI DI (or from app lifespan
    when serving from ``app.state.pipeline_registry``).
    """
    # Local imports avoid pulling the full step graph during base-class tests.
    from app.pipelines.pipelines.cv import NwoCvPipeline
    from app.pipelines.pipelines.external_partners import ExternalCollaborationPartnersPipeline
    from app.pipelines.pipelines.layman import LaymanSummaryPipeline
    from app.pipelines.pipelines.output_matching import OutputMatchingOnSubjectPipeline
    from app.pipelines.pipelines.recent import (
        RecentPublicationsByTopicPipeline,
        RecentPublicationsPipeline,
    )
    from app.pipelines.pipelines.top_collaborators import TopCollaboratorsPipeline
    from app.pipelines.pipelines.top_external_on_subject import TopExternalCollaborationsOnSubjectPipeline
    from app.pipelines.pipelines.top_orgs import TopOrganizationsPipeline
    from app.pipelines.pipelines.top_topics import TopResearchTopicsPipeline

    from app.pipelines.pipelines.topic_experts import TopicExpertsPipeline

    return {
        PipelineName.laymanSummary: LaymanSummaryPipeline(connections, publications, ai),
        PipelineName.cv: NwoCvPipeline(connections, publications, ai),
        PipelineName.topOrganizations: TopOrganizationsPipeline(connections, publications, ai),
        PipelineName.topCollaborators: TopCollaboratorsPipeline(connections, publications, ai),
        PipelineName.recentPublications: RecentPublicationsPipeline(connections, publications, ai),
        # Legacy id: same behaviour as ``RecentPublicationsPipeline`` with optional topic,
        # but uses the ``recentPublicationsByTopic`` instruction text from ``PIPELINE_PROMPTS``.
        PipelineName.recentPublicationsByTopic: RecentPublicationsByTopicPipeline(
            connections, publications, ai
        ),
        PipelineName.outputMatchingOnSubject: OutputMatchingOnSubjectPipeline(
            connections, publications, ai
        ),
        PipelineName.topResearchTopics: TopResearchTopicsPipeline(connections, publications, ai),
        # Subject-filtered external partners (G1 + placeholder ranking until graph edges ship).
        PipelineName.topExternalCollaborationsOnSubject: TopExternalCollaborationsOnSubjectPipeline(
            connections, publications, ai
        ),
        PipelineName.externalCollaborationPartners: ExternalCollaborationPartnersPipeline(
            connections, publications, ai
        ),
        PipelineName.topicExperts: TopicExpertsPipeline(connections, publications, ai),
    }
